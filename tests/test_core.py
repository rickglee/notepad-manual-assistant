import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import httpx
from npp_assistant.config import Settings
from npp_assistant.knowledge import build_index, fingerprint, load_knowledge
from npp_assistant.retrieval import Retriever
from npp_assistant.conversation import Conversation
from npp_assistant.llm import ModelClient
from npp_assistant.qa import Assistant, REVIEW_INSUFFICIENT, valid_citations
from npp_assistant.diagnostics import AppError

class CoreTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data=load_knowledge()
        cls.retriever=Retriever(cls.data['chunks'],cls.data['lexical'])

    def test_knowledge_has_provenance(self):
        self.assertGreater(len(self.data['chunks']),100)
        for c in self.data['chunks']:
            self.assertTrue(c['source'].startswith('https://npp-user-manual.org/'))
        self.assertEqual(len({c['id'] for c in self.data['chunks']}),len(self.data['chunks']))

    def test_index_detects_changes_preserves_regex(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            docs=root/'docs'
            docs.mkdir()
            file=docs/'test.md'
            file.write_text('# Search\n来源：https://example.com\n## Regex\n`^\\h*\\R`\nreplace empty\n```python\n# not a heading\nprint(1)\n```','utf-8')
            first=build_index(docs,root/'index.json')
            self.assertIn('`^\\h*\\R`',first['chunks'][-1]['text'])
            self.assertIn('# not a heading',first['chunks'][-1]['text'])
            self.assertNotIn('not a heading',first['chunks'][-1]['title'])
            before=fingerprint(docs)
            file.write_text(file.read_text('utf-8')+' changed','utf-8')
            self.assertNotEqual(before,fingerprint(docs))

    def test_retrieval_recall(self):
        cases=json.loads((Path(__file__).parent/'cases.json').read_text('utf-8'))
        found=[]
        for case in cases:
            if case['kind']=='supported':
                hits=self.retriever.search(case['question'])
                found.append(any(case['expected'] in h['chunk']['title'] for h in hits))
        self.assertGreaterEqual(sum(found),18,str(found))

    def test_context_followup_and_topic_switch(self):
        c=Conversation()
        c.commit('如何安装插件？','使用插件管理器。')
        self.assertIn('插件',c.retrieval_query('那安装失败怎么办？'))
        self.assertIn('插件',c.retrieval_query('安装按钮灰了'))
        c.commit('安装按钮灰了','检查是否勾选插件。')
        self.assertEqual(c.retrieval_query('那怎么把文件转成UTF-8？'),'那怎么把文件转成UTF-8？')
        self.assertEqual(c.retrieval_query('怎么转换编码？'),'怎么转换编码？')
        self.assertEqual(Conversation().history(),[])

    def test_context_bounded(self):
        c=Conversation()
        for _ in range(40): c.commit('x'*1000,'y'*1000)
        self.assertLessEqual(len(c.messages),20)
        self.assertLessEqual(sum(len(m['content']) for m in c.history()),10000)

    def test_citations(self):
        sources=[{'id':'C0001'}]
        self.assertTrue(valid_citations('步骤 [C0001]',sources))
        self.assertFalse(valid_citations('步骤 [C9999]',sources))
        self.assertFalse(valid_citations('没有来源',sources))

    def client(self,handler,key='test-key'):
        return ModelClient(Settings(),key,httpx.MockTransport(handler))

    def test_api_payload_and_success(self):
        def handler(request):
            self.assertEqual(request.url.path,'/chat/completions')
            self.assertEqual(request.headers['Authorization'],'Bearer test-key')
            self.assertEqual(json.loads(request.content)['messages'][0]['content'],'hello')
            return httpx.Response(200,json={'choices':[{'message':{'content':'OK'}}]})
        self.assertEqual(self.client(handler).chat([dict(role='user',content='hello')]),'OK')

    def test_api_errors_and_empty(self):
        for code in [400,401,402,403,404,429,500,503]:
            with self.subTest(code=code), patch('npp_assistant.llm.time.sleep'):
                with self.assertRaises(AppError): self.client(lambda request:httpx.Response(code)).chat([])
        for payload in [{},{'choices':[]},{'choices':[{'message':{'content':''}}]}]:
            with self.assertRaises(AppError): self.client(lambda request:httpx.Response(200,json=payload)).chat([])

    def test_timeout_does_not_retry(self):
        calls=[]
        def handler(request):
            calls.append(1)
            raise httpx.ReadTimeout('timeout')
        with self.assertRaises(AppError):self.client(handler).chat([])
        self.assertEqual(len(calls),1)

    def test_probe_uses_small_request_without_retry(self):
        calls=[]
        def handler(request):
            calls.append(1)
            self.assertEqual(json.loads(request.content)['max_tokens'],256)
            self.assertLessEqual(request.extensions['timeout']['read'],15)
            return httpx.Response(503,json={'message':'temporarily unavailable'})
        with self.assertRaises(AppError):self.client(handler).probe()
        self.assertEqual(len(calls),1)

    def test_probe_reasoning_only_reports_reachable(self):
        data={'choices':[{'finish_reason':'length','message':{'content':None,'reasoning_content':'PRIVATE_THINKING'}}],
            'usage':{'prompt_tokens':10,'completion_tokens':256,'total_tokens':266}}
        result=self.client(lambda request:httpx.Response(200,json=data)).probe()
        self.assertFalse(result.verified)
        self.assertIn('HTTP 状态：200',result.text)
        self.assertIn('completion_tokens：256',result.text)
        self.assertIn('length',result.text)
        self.assertNotIn('PRIVATE_THINKING',result.text)

    def test_text_blocks_supported(self):
        data={'choices':[{'message':{'content':[{'type':'text','text':'操作步骤'},{'type':'text','text':'[C0001]'}]}}]}
        text=self.client(lambda request:httpx.Response(200,json=data)).chat([])
        self.assertEqual(text,'操作步骤\n[C0001]')

    def test_chat_reasoning_not_answer(self):
        data={'choices':[{'finish_reason':'stop','message':{'content':'','reasoning_content':'PRIVATE_THINKING'}}]}
        with self.assertRaises(AppError) as caught:
            self.client(lambda request:httpx.Response(200,json=data)).chat([])
        self.assertIn('没有最终答案',str(caught.exception))
        self.assertNotIn('PRIVATE_THINKING',str(caught.exception))

    def test_chat_truncated_answer_rejected(self):
        data={'choices':[{'finish_reason':'length','message':{'content':'incomplete answer'}}]}
        with self.assertRaises(AppError) as caught:
            self.client(lambda request:httpx.Response(200,json=data)).chat([])
        self.assertIn('长度限制',str(caught.exception))

    def test_http200_business_error_explained(self):
        with self.assertRaises(AppError) as caught:
            self.client(lambda request:httpx.Response(200,json={'code':30001,'message':'Business failure'})).chat([])
        self.assertIn('业务错误',str(caught.exception))
        self.assertIn('30001',str(caught.exception))

    def test_malformed_response_has_shape_not_body(self):
        with self.assertRaises(AppError) as caught:
            self.client(lambda request:httpx.Response(200,json={'choices':[],'private':'do not disclose'})).chat([])
        self.assertIn('响应顶层字段',str(caught.exception))
        self.assertNotIn('do not disclose',str(caught.exception))

    def test_probe_success_requires_answer(self):
        data={'choices':[{'finish_reason':'stop','message':{'content':'OK'}}]}
        result=self.client(lambda request:httpx.Response(200,json=data)).probe()
        self.assertTrue(result.verified)
        self.assertIn('已收到模型回答正文',result.text)

    def test_siliconflow_probe_does_not_generate_tokens(self):
        settings=Settings(base_url='https://api.siliconflow.cn/v1',model='XingChenAGI/Xing4.0-29B')
        calls=[]
        def handler(request):
            calls.append(request.method)
            self.assertEqual(request.method,'GET')
            self.assertEqual(request.url.path,'/v1/models')
            self.assertEqual(request.url.params['sub_type'],'chat')
            self.assertEqual(request.headers['Authorization'],'Bearer test-key')
            return httpx.Response(200,json={'object':'list','data':[{'id':settings.model}]})
        result=ModelClient(settings,'test-key',httpx.MockTransport(handler)).probe()
        self.assertFalse(result.verified)
        self.assertEqual(result.status,'连接成功（仅接口认证）')
        self.assertEqual(calls,['GET'])

    def test_siliconflow_missing_model_not_silently_switched(self):
        settings=Settings(base_url='https://api.siliconflow.cn/v1',model='missing')
        result=ModelClient(settings,'test-key',httpx.MockTransport(lambda request:httpx.Response(200,json={'data':[{'id':'other-paid-model'}]}))).probe()
        self.assertEqual(result.status,'连接已通，模型未找到')
        self.assertEqual(settings.model,'missing')

    def test_siliconflow_probe_explains_auth_error(self):
        settings=Settings(base_url='https://api.siliconflow.cn/v1')
        with self.assertRaises(AppError) as caught:
            ModelClient(settings,'test-key',httpx.MockTransport(lambda request:httpx.Response(401,json={'message':'Invalid token'}))).probe()
        self.assertIn('HTTP 401',str(caught.exception))
        self.assertIn('未发送生成请求',str(caught.exception))

    def test_non_ascii_key_rejected_before_network(self):
        for key in ('fake-中文-key','fake-'+chr(0x200b)+'key'):
            calls=[]
            client=self.client(lambda request:calls.append(request),key=key)
            with self.assertRaises(AppError) as caught:client.probe()
            self.assertIn('请求尚未发送',str(caught.exception))
            self.assertNotIn(key,str(caught.exception))
            self.assertEqual(calls,[])

    def test_key_boundary_invisible_formatting_trimmed(self):
        key=chr(0xfeff)+' fake-key '+chr(0x200b)
        def handler(request):
            self.assertEqual(request.headers['Authorization'],'Bearer fake-key')
            return httpx.Response(200,json={'choices':[{'message':{'content':'OK'}}]})
        self.assertEqual(self.client(handler,key=key).chat([]),'OK')

    def test_internal_key_whitespace_rejected_before_network(self):
        for key in ('fake key','fake\nkey','fake\tkey'):
            with self.assertRaises(AppError) as caught:
                self.client(lambda request:self.fail('network must not be reached'),key=key).chat([])
            self.assertIn('请求尚未发送',str(caught.exception))

    def test_other_encoding_error_not_misreported_as_balance(self):
        def handler(request):
            raise UnicodeEncodeError('ascii','\u4e2d',0,1,'example')
        with self.assertRaises(AppError) as caught:self.client(handler).chat([])
        self.assertIn('代理配置',str(caught.exception))
        self.assertNotIn('额度',str(caught.exception))

    def test_provider_error_preserves_reason_and_redacts_key(self):
        payload={'code':30001,'message':'Balance insufficient; token test-key; Bearer another-secret; sk-secret12345; a@example.com'}
        with self.assertRaises(AppError) as caught:
            self.client(lambda request:httpx.Response(402,json=payload)).chat([])
        message=str(caught.exception)
        self.assertIn('HTTP 402',message)
        self.assertIn('30001',message)
        self.assertIn('Balance insufficient',message)
        self.assertIn('api.deepseek.com',message)
        for secret in ('test-key','another-secret','sk-secret12345','a@example.com'):
            self.assertNotIn(secret,message)

    def test_nested_provider_error(self):
        with self.assertRaises(AppError) as caught:
            self.client(lambda request:httpx.Response(403,json={'error':{'code':'model_access_denied','message':'Verify identity'}})).chat([])
        self.assertIn('model_access_denied',str(caught.exception))
        self.assertIn('Verify identity',str(caught.exception))

    def test_html_error_is_not_dumped(self):
        with self.assertRaises(AppError) as caught:
            self.client(lambda request:httpx.Response(502,text='<html>secret content</html>')).chat([])
        self.assertNotIn('secret content',str(caught.exception))
        self.assertIn('HTTP 502',str(caught.exception))

    def test_limited_retry(self):
        calls=[]
        def handler(request):
            calls.append(1)
            return httpx.Response(429) if len(calls)==1 else httpx.Response(200,json={'choices':[{'message':{'content':'OK'}}]})
        with patch('npp_assistant.llm.time.sleep'):
            self.assertEqual(self.client(handler).chat([]),'OK')
        self.assertEqual(len(calls),2)

    def test_key_and_config_validation(self):
        with self.assertRaises(AppError):self.client(lambda r:None,key='').chat([])
        for url in ['http://example.com','https://user:secret@example.com','https://example.com?secret=x',
                    'https://:443/v1','https://@example.com']:
            with self.assertRaises(ValueError):Settings(base_url=url).validate()

    def test_probe_declined_response_with_text_is_unverified(self):
        choice={'message':{'content':'Request declined','refusal':'declined'},'finish_reason':'stop'}
        client=self.client(lambda request:httpx.Response(200,json={'choices':[choice]}))
        result=client.probe()
        self.assertFalse(result.verified)
        self.assertIn('拒绝',result.text)

    def test_config_corruption_and_no_secret_persistence(self):
        with tempfile.TemporaryDirectory() as tmp, patch('npp_assistant.config.DATA_DIR',Path(tmp)):
            path=Path(tmp)/'settings.json'
            path.write_text('broken json','utf-8')
            self.assertEqual(Settings.load().base_url,'https://api.deepseek.com')
            Settings(model='custom-model').save()
            data=json.loads(path.read_text('utf-8'))
            self.assertNotIn('key',data)
            self.assertEqual(Settings.load().model,'custom-model')

    def test_corrupt_index_rebuilds_in_cache(self):
        import npp_assistant.knowledge as knowledge
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            docs=root/'resources'/'docs'
            docs.mkdir(parents=True)
            (docs/'a.md').write_text('# Heading\n来源：https://npp-user-manual.org/docs/searching/\n正文内容','utf-8')
            (root/'resources'/'index.json').write_text('broken','utf-8')
            with patch.object(knowledge,'RESOURCE_DIR',root/'resources'),patch('npp_assistant.config.DATA_DIR',root/'cache'):
                data=knowledge.load_knowledge()
            self.assertEqual(len(data['chunks']),1)
            self.assertTrue((root/'cache'/'index.json').exists())
            self.assertEqual((root/'resources'/'index.json').read_text('utf-8'),'broken')

    def test_precomputed_index_matches_rebuilt_search(self):
        rebuilt=Retriever(self.data['chunks'])
        self.assertEqual(self.retriever.search('如何安装插件'),rebuilt.search('如何安装插件'))

    def test_no_evidence_no_api(self):
        class Never:
            def chat(self,messages):raise AssertionError('must not call')
        answer=Assistant(self.retriever).ask('xyzqzwk',Conversation(),Never())
        self.assertFalse(answer.sources)

    def test_answer_and_citation_repair(self):
        hits=self.retriever.search('怎么安装插件')
        identifier=hits[0]['chunk']['id']
        class Fake:
            def __init__(self):self.calls=0
            def chat(self,messages):
                self.calls+=1
                return '引用错误 [C99999]' if self.calls==1 else f'安装步骤 [{identifier}]'
        fake=Fake()
        c=Conversation()
        answer=Assistant(self.retriever).ask('怎么安装插件',c,fake)
        self.assertEqual(fake.calls,2)
        self.assertIn(identifier,answer.text)
        self.assertEqual(c.messages,[]) # Commit happens only when the UI accepts the result.

    def test_bad_citations_fail_closed(self):
        class Fake:
            def chat(self,messages):return '虚构 [C99999]'
        with self.assertRaises(AppError):Assistant(self.retriever).ask('怎么安装插件',Conversation(),Fake())

    def test_valid_citation_draft_still_goes_through_model_review(self):
        question = '怎么安装插件'
        source = self.retriever.search(question)[0]['chunk']
        draft = f"在 File 菜单安装插件。[{source['id']}]"
        final = f"在 Plugins 菜单打开 Plugins Admin。[{source['id']}]"
        assistant = Assistant(self.retriever)
        statuses = []

        with patch('npp_assistant.llm.ModelClient.chat', side_effect=[draft, final]) as chat:
            answer = assistant.ask(question, Conversation(), ModelClient(Settings(), 'test-key'), statuses.append)

        self.assertEqual(chat.call_count, 2)
        initial_request = chat.call_args_list[0].args[0]
        review_request = chat.call_args_list[1].args[0]
        self.assertIn(source['text'], initial_request[-1]['content'])
        self.assertEqual(review_request[-3], initial_request[-1])
        self.assertEqual(review_request[-2], {'role': 'assistant', 'content': draft})
        self.assertIn('该片段实际支持所引用的结论', review_request[0]['content'])
        self.assertIn('正在自查回答和引用…', statuses)
        self.assertEqual(answer.text, final)
        self.assertEqual(answer.generation_calls, 2)

    def test_review_can_report_insufficient_evidence(self):
        identifier = self.retriever.search('怎么安装插件')[0]['chunk']['id']
        model = ModelClient(Settings(), 'test-key')
        with patch.object(model, 'chat', side_effect=[f'初稿 [{identifier}]', REVIEW_INSUFFICIENT]) as chat:
            answer = Assistant(self.retriever).ask('怎么安装插件', Conversation(), model)
        self.assertEqual(chat.call_count, 2)
        self.assertEqual(answer.kind, 'insufficient')
        self.assertEqual(answer.generation_calls, 2)
        self.assertIn('不足以确认答案', answer.text)
        self.assertTrue(answer.sources)

    def test_input_limits(self):
        for question in ['', 'x'*3001]:
            with self.assertRaises(AppError):Assistant(self.retriever).ask(question,Conversation(),None)

if __name__=='__main__':unittest.main()
