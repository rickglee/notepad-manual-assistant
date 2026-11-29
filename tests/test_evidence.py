import re
import unittest
from npp_assistant.evidence import plugin_names,mentions
from npp_assistant.qa import Assistant
from npp_assistant.knowledge import load_knowledge
from npp_assistant.retrieval import Retriever
from npp_assistant.conversation import Conversation

class NeverCall:
    def chat(self,messages):
        raise AssertionError('Unknown named plugins must not trigger API calls')

class EvidenceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        data=load_knowledge()
        cls.assistant=Assistant(Retriever(data['chunks'],data['lexical']))

    def test_unseen_plugin_names_not_a_fixed_blacklist(self):
        for name in ('NppQuantumCloud','NebulaPreviewTool','FictionalWidget987'):
            with self.subTest(name=name):
                result=self.assistant.ask(f'{name} 插件怎么安装？默认快捷键是什么？',Conversation(),NeverCall())
                self.assertIn(name,result.text)
                self.assertIn('无法确认',result.text)
                self.assertIn('不等于',result.text)
                self.assertFalse(result.sources)
                self.assertNotIn('点击 Install',result.text)

    def test_unknown_plugin_followup_does_not_inherit_false_fact(self):
        c=Conversation()
        c.commit('NppQuantumCloud 插件怎么安装？','错误历史：搜索它并安装。')
        result=self.assistant.ask('那它默认快捷键呢？',c,NeverCall())
        self.assertIn('无法确认',result.text)

    def test_generic_interface_words_are_not_plugin_names(self):
        for q in ('Notepad++ 怎么安装插件？','Plugins Admin 里的 Install 按钮灰色怎么办？',
                  '如何修改插件快捷键 Ctrl+Alt+M？'):
            self.assertEqual(plugin_names(q),[],q)

    def test_chinese_explicit_name_is_guarded(self):
        for q in ('“量子云助手”插件怎么安装？','名为量子云助手的插件怎么安装？'):
            self.assertIn('量子云助手',plugin_names(q))
            result=self.assistant.ask(q,Conversation(),NeverCall())
            self.assertIn('无法确认',result.text)

    def test_english_question_extracts_identity(self):
        self.assertEqual(plugin_names('How do I install NppQuantumCloud plugin?'),['NppQuantumCloud'])
        self.assertEqual(plugin_names('JSON Viewer 插件怎么安装？'),['JSON Viewer'])

    def test_urls_not_treated_as_plugin_identities(self):
        self.assertEqual(plugin_names('NppExec 插件 https://example.com/project'),['NppExec'])

    def test_similar_names_do_not_count_as_same_plugin(self):
        chunk=dict(title='plugins',text='NppExecPro is mentioned')
        self.assertFalse(mentions(chunk,'NppExec'))
        self.assertTrue(mentions(chunk,'NppExecPro'))

    def test_known_plugin_receives_specific_evidence_and_constraints(self):
        class Fake:
            def __init__(self):self.calls=0
            def chat(fake,messages):
                fake.calls+=1
                self.assertIn('通用安装流程不能证明',messages[0]['content'])
                evidence_message=next(m for m in messages if '【本轮参考文档' in m['content'])
                self.assertIn('NppExec',evidence_message['content'])
                identifier=re.search(r'\[(C\d+)\]',evidence_message['content']).group(1)
                return f'文档提及 NppExec；具体功能和安装条件以该片段说明为准。[{identifier}]'
        fake=Fake()
        result=self.assistant.ask('NppExec 插件有哪些说明？',Conversation(),fake)
        self.assertEqual(fake.calls,2)
        self.assertTrue(any(mentions(c,'NppExec') for c in result.sources))

    def test_topic_switch_does_not_carry_unknown_plugin(self):
        c=Conversation()
        c.commit('NppQuantumCloud 插件怎么安装？','无法确认。')
        query=c.retrieval_query('怎么把文件转成 UTF-8？')
        self.assertEqual(plugin_names(query),[])

if __name__=='__main__':unittest.main()
