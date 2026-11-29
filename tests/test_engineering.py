import copy
from concurrent.futures import ThreadPoolExecutor
from dataclasses import FrozenInstanceError
import json
from pathlib import Path
import re
import tempfile
import unittest
from unittest.mock import Mock, patch
import httpx
import hashlib
from scripts.build_release import verify_manifest
from npp_assistant.config import Settings
from npp_assistant.contracts import QueryPolicy
from npp_assistant.conversation import Conversation
from npp_assistant.diagnostics import AppError, REQUEST_ID, log_event, operation
from npp_assistant.knowledge import build_index, load_knowledge, validate_index
from npp_assistant.llm import ModelClient
from npp_assistant.qa import Assistant
from npp_assistant.retrieval import Retriever
from npp_assistant.storage import atomic_json


class EngineeringTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data=load_knowledge()
        cls.retriever=Retriever(cls.data['chunks'],cls.data['lexical'])

    def test_settings_bad_types_fall_back(self):
        with tempfile.TemporaryDirectory() as tmp,patch('npp_assistant.config.DATA_DIR',Path(tmp)):
            for payload in ([],True,{'model':7},{'base_url':[]},{'timeout':True},{'timeout':'60'}):
                (Path(tmp)/'settings.json').write_text(json.dumps(payload),'utf-8')
                self.assertEqual(Settings.load(),Settings())

    def test_settings_reject_bad_port_and_whitespace(self):
        for url in ('https://example.com:bad','https://exa mple.com'):
            with self.assertRaises(ValueError):Settings(base_url=url).validate()

    def test_configuration_and_budget_are_frozen(self):
        with self.assertRaises(FrozenInstanceError):Settings().model='other'
        with self.assertRaises(FrozenInstanceError):QueryPolicy().top_k=100
        for values in ({'top_k':0},{'minimum_score':float('nan')},{'evidence_chars':True}):
            with self.assertRaises(ValueError):QueryPolicy(**values)

    def test_atomic_failure_preserves_previous_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'settings.json'
            atomic_json(path,{'version':'old'})
            with patch('npp_assistant.storage.os.replace',side_effect=PermissionError('locked')):
                with self.assertRaises(PermissionError):atomic_json(path,{'version':'new'})
            self.assertEqual(json.loads(path.read_text('utf-8')),{'version':'old'})
            self.assertEqual(list(Path(tmp).glob('*.tmp')),[])

    def test_atomic_invalid_json_cleans_temporary_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'index.json'
            atomic_json(path,{'good':1})
            with self.assertRaises(ValueError):atomic_json(path,{'bad':float('nan')})
            self.assertEqual(json.loads(path.read_text('utf-8')),{'good':1})
            self.assertEqual(list(Path(tmp).glob('*.tmp')),[])

    def test_concurrent_writes_publish_complete_json(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'settings.json'
            with ThreadPoolExecutor(max_workers=4) as pool:
                list(pool.map(lambda i:atomic_json(path,{'sequence':i,'payload':'x'*1000}),range(16)))
            data=json.loads(path.read_text('utf-8'))
            self.assertIn(data['sequence'],range(16))
            self.assertEqual(data['payload'],'x'*1000)
            self.assertEqual(list(Path(tmp).glob('*.tmp')),[])

    def test_user_cache_is_reused_after_rebuild(self):
        import npp_assistant.knowledge as knowledge
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            docs=root/'resources/docs'
            docs.mkdir(parents=True)
            (docs/'a.md').write_text('# Example\n来源：https://npp-user-manual.org/docs/searching/\n测试正文','utf-8')
            with patch.object(knowledge,'RESOURCE_DIR',root/'resources'),patch('npp_assistant.config.DATA_DIR',root/'cache'):
                first=knowledge.load_knowledge()
                with patch.object(knowledge,'build_index',side_effect=AssertionError('cache must be reused')):
                    self.assertEqual(knowledge.load_knowledge(),first)

    def test_index_rejects_duplicate_ids_and_nonfinite_statistics(self):
        for mutation in ('duplicate','nan','negative_count','wrong_df','non_object'):
            with self.subTest(mutation=mutation):
                data=copy.deepcopy(self.data)
                if mutation=='duplicate':data['chunks'][1]['id']=data['chunks'][0]['id']
                elif mutation=='nan':data['lexical']['average']=float('nan')
                elif mutation=='negative_count':data['lexical']['counts'][0]['broken']=-1
                elif mutation=='wrong_df':data['lexical']['df']['broken']=1
                else:data=[]
                with self.assertRaises(ValueError):validate_index(data,self.data['fingerprint'])

    def test_query_policy_limits_input_and_evidence(self):
        assistant=Assistant(self.retriever,QueryPolicy(max_question_chars=5))
        with self.assertRaises(AppError) as caught:assistant.ask('这是一段超过五字的问题',Conversation(),None)
        self.assertEqual(caught.exception.code,'invalid_input')
        with self.assertRaises(AppError):assistant.ask(None,Conversation(),None)
        answer=Assistant(self.retriever,QueryPolicy(evidence_chars=1)).ask('如何安装插件？',Conversation(),None)
        self.assertEqual(answer.kind,'insufficient')
        self.assertEqual(answer.generation_calls,0)

    def test_application_accepts_ports_without_qt_or_http_client(self):
        chunk=dict(id='C0001',file='sample.md',title='文档',text='操作依据',source='https://example.com')
        class Search:
            chunks=[chunk]
            def search(search,query,limit=5):
                self.assertEqual(limit,1)
                return [dict(chunk=chunk,score=10)]
        class Model:
            def chat(model,messages):return '依据文档执行。[C0001]'
        answer=Assistant(Search(),QueryPolicy(top_k=1)).ask('如何打开文件？',Conversation(),Model())
        self.assertEqual(answer.generation_calls,2)
        self.assertRegex(answer.request_id,r'^[0-9a-f]{12}$')
        self.assertGreaterEqual(answer.elapsed_ms,0)

    def test_local_decisions_have_request_id_but_no_generation(self):
        assistant=Assistant(self.retriever)
        a=assistant.ask('那个怎么设置？',Conversation(),None)
        b=assistant.ask('那个怎么设置？',Conversation(),None)
        self.assertNotEqual(a.request_id,b.request_id)
        self.assertEqual(a.generation_calls,0)

    def test_trace_context_does_not_leak_between_threads(self):
        def run(_):
            with operation('test') as first:
                with operation('nested') as nested:self.assertEqual(first,nested)
            self.assertEqual(REQUEST_ID.get(),'')
            return first
        with patch('npp_assistant.diagnostics.logger',return_value=Mock()),ThreadPoolExecutor(max_workers=4) as pool:
            identifiers=list(pool.map(run,range(16)))
        self.assertEqual(len(set(identifiers)),16)

    def test_log_fields_reject_content_and_keys(self):
        with patch('npp_assistant.diagnostics.logger') as logger:
            with self.assertRaises(ValueError):log_event('qa.completed',question='private')
            with self.assertRaises(ValueError):log_event('qa.completed',key='private')
            logger.assert_not_called()

    def test_error_log_records_code_without_exception_content(self):
        capture=Mock()
        with patch('npp_assistant.diagnostics.logger',return_value=capture):
            with self.assertRaises(AppError):
                with operation('test'):raise AppError('PRIVATE_KEY_AND_QUESTION',code='timeout')
        text=' '.join(str(call) for call in capture.info.call_args_list)
        self.assertNotIn('PRIVATE_KEY_AND_QUESTION',text)
        self.assertIn('timeout',text)
        self.assertEqual(REQUEST_ID.get(),'')

    def test_log_directory_failure_does_not_break_local_answer(self):
        with patch('npp_assistant.diagnostics.logger',side_effect=PermissionError('disk')):
            answer=Assistant(self.retriever).ask('那个怎么设置？',Conversation(),None)
        self.assertEqual(answer.kind,'clarification')

    def test_network_error_has_machine_readable_code(self):
        def timeout(request):raise httpx.ReadTimeout('PRIVATE')
        for handler,code in ((timeout,'timeout'),(lambda request:httpx.Response(401),'http_401')):
            with self.assertRaises(AppError) as caught:
                ModelClient(Settings(),'fake-key',httpx.MockTransport(handler)).chat([])
            self.assertEqual(caught.exception.code,code)

    def test_release_manifest_rejects_corrupted_binary(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            (root/'app.exe').write_bytes(b'original')
            manifest=dict(schema=1,version='test',files={'app.exe':hashlib.sha256(b'original').hexdigest()},
                          runtime=dict(passed=True,frozen=True,version='test'))
            atomic_json(root/'manifest.json',manifest)
            self.assertEqual(verify_manifest(root/'manifest.json')['version'],'test')
            (root/'app.exe').write_bytes(b'changed')
            with self.assertRaises(ValueError):verify_manifest(root/'manifest.json')

    def test_release_manifest_rejects_unsafe_paths_and_schema(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            for manifest in ([],{'schema':1,'version':'test','files':{'../outside.exe':'bad'},'runtime':{}},
                             {'schema':1,'version':'test','files':{},'runtime':[]}):
                atomic_json(root/'manifest.json',manifest)
                with self.assertRaises(ValueError):verify_manifest(root/'manifest.json')

if __name__=='__main__':unittest.main()
