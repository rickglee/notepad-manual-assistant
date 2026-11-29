import re
import unittest
from npp_assistant.answer_policy import answer_issues, preflight
from npp_assistant.conversation import Conversation
from npp_assistant.diagnostics import AppError
from npp_assistant.evidence import plugin_names
from npp_assistant.knowledge import load_knowledge
from npp_assistant.qa import Assistant
from npp_assistant.retrieval import Retriever, expand


class QualityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        data=load_knowledge()
        cls.assistant=Assistant(Retriever(data['chunks'],data['lexical']))

    def test_explicit_topic_switch_overrides_followup_prefix(self):
        c=Conversation()
        c.commit('NppQuantumCloud 插件怎么安装？','无法确认')
        self.assertEqual(c.retrieval_query('那怎么把文件转成UTF-8？'),'那怎么把文件转成UTF-8？')
        self.assertEqual(c.history('那怎么把文件转成UTF-8？'),[])

    def test_followup_uses_only_active_topic(self):
        c=Conversation()
        c.commit('如何安装插件？','插件步骤')
        c.commit('怎么转换编码 UTF-8？','编码步骤')
        query=c.retrieval_query('还是乱码怎么办？')
        self.assertIn('UTF-8',query)
        self.assertNotIn('插件',query)
        self.assertNotIn('插件步骤',str(c.history('还是乱码怎么办？')))

    def test_followup_can_resume_older_topic_without_interleaved_history(self):
        conversation = Conversation()
        plugin_question = 'NppExec 插件怎么安装？'
        plugin_followup = '那安装失败怎么办？'
        encoding_question = '怎么把文件转成 UTF-8？'
        conversation.commit(plugin_question, '打开 Plugins Admin。')
        conversation.commit(plugin_followup, '请记录报错。')
        conversation.commit(encoding_question, '选择转为 UTF-8。')
        conversation.commit('怎么进入全屏？', '按 F11。')
        question = '刚才那个插件的安装按钮灰了怎么办？'
        self.assertEqual(conversation.retrieval_query(question), f'{plugin_question} {plugin_followup} {question}')
        self.assertEqual([message['content'] for message in conversation.history(question)],
                         [plugin_question, '打开 Plugins Admin。', plugin_followup, '请记录报错。'])
        self.assertEqual(conversation.history('怎么卸载插件？'), [])

    def test_resumed_topic_becomes_active_for_the_next_followup(self):
        conversation = Conversation()
        plugin_question = 'NppExec 插件怎么安装？'
        encoding_question = '怎么把文件转成 UTF-8？'
        resume_plugin = '回到插件问题，安装按钮灰了怎么办？'
        conversation.commit(plugin_question, '打开 Plugins Admin。')
        conversation.commit(encoding_question, '选择转为 UTF-8。')
        conversation.commit(resume_plugin, '先检查复选框。')
        self.assertEqual(conversation.context_questions('那它的快捷键呢？'), [plugin_question, resume_plugin])
        self.assertEqual([message['content'] for message in conversation.history('还是点不了')],
                         [plugin_question, '打开 Plugins Admin。', resume_plugin, '先检查复选框。'])
        self.assertEqual(conversation.context_questions('回到编码问题，保存时要选哪种？'), [encoding_question])

    def test_repeated_failure_keeps_context_and_asks_conditions(self):
        c=Conversation()
        c.commit('怎样安装插件？','步骤')
        class Never:
            def chat(self,messages):raise AssertionError('clarification must be local')
        answer=self.assistant.ask('勾上了，仍然不能点',c,Never())
        self.assertEqual(answer.kind,'clarification')
        self.assertIn('版本',answer.text)

    def test_incomplete_question_without_context_is_clarified(self):
        result=preflight('那个怎么设置？','那个怎么设置？')
        self.assertEqual(result.kind,'clarification')
        self.assertIn('具体',result.text)
        # A meaningful explicit topic must not be swallowed by the ambiguity rule.
        self.assertIsNone(preflight('这个文件怎么设置UTF-8？','这个文件怎么设置UTF-8？'))

    def test_detailed_failure_can_reach_model(self):
        c=Conversation()
        c.commit('怎样安装插件？','步骤')
        q='已经勾选，版本 8.6，报错：HTTP 403，如何处理？'
        self.assertIsNone(preflight(q,c.retrieval_query(q)))

    def test_named_plugin_shortcut_followup_keeps_entity(self):
        c=Conversation()
        c.commit('NppExec 插件有哪些功能？','文档')
        self.assertIn('NppExec',c.retrieval_query('那它的快捷键呢？'))

    def test_long_followup_chain_keeps_topic_anchor(self):
        c=Conversation()
        c.commit('NppExec 插件有哪些功能？','资料')
        for q in ('那它怎么配置？','为什么失败？','还是不行','需要提供哪些信息？'):
            c.commit(q,'请补充条件')
        self.assertIn('NppExec',c.retrieval_query('那它的快捷键呢？'))

    def test_completed_check_does_not_force_failure_clarification(self):
        self.assertIsNone(preflight('已经勾选了，接下来怎么安装？','如何安装插件？ 已经勾选了，接下来怎么安装？'))

    def test_comparison_preserves_both_topics(self):
        c=Conversation()
        c.commit('怎么转换换行符？','步骤')
        c.commit('怎么自动换行？','步骤')
        query=c.retrieval_query('这两者有什么区别？')
        self.assertIn('换行符',query)
        self.assertIn('自动换行',query)

    def test_alias_boundary_and_wrap_do_not_add_eol(self):
        self.assertNotIn('eol conversion',expand('如何启用自动换行'))
        self.assertNotIn('eol conversion',expand('self selection'))
        self.assertNotIn('自动换行',expand('word count'))
        self.assertIn('自动换行',expand('word wrap'))

    def test_exact_term_beats_single_expansion_term(self):
        chunks=[dict(id='C1',title='独有词项',text='uniqueoperation'),
                dict(id='C2',title='通用说明',text='plugin')]
        hits=Retriever(chunks).search('uniqueoperation 插件')
        self.assertEqual(hits[0]['chunk']['id'],'C1')

    def test_platform_tokens_are_not_plugin_identities(self):
        self.assertEqual(plugin_names('Win11 x64 下 NppExec 插件如何使用？'),['NppExec'])

    def test_valid_citation_does_not_allow_known_overclaim(self):
        issues=answer_issues('最常见原因就是没有勾选。[C0001]',[dict(id='C0001')])
        self.assertTrue(issues)
        self.assertEqual(answer_issues('先检查是否勾选。[C0001]',[dict(id='C0001')]),[])

    def test_negative_recovery_warning_is_allowed(self):
        for text in ('不能保证恢复。[C0001]','这不是唯一原因。[C0001]','不要认定这是最常见原因。[C0001]'):
            self.assertEqual(answer_issues(text,[dict(id='C0001')]),[],text)

    def test_overclaim_is_corrected_in_the_single_review(self):
        class Fake:
            def __init__(self):self.calls=0
            def chat(fake,messages):
                fake.calls+=1
                identifier=re.search(r'\[(C\d+)\]',messages[-1]['content'] if fake.calls==1 else messages[-3]['content']).group(1)
                return ('最常见原因是没有勾选。' if fake.calls==1 else '先检查是否勾选。')+f'[{identifier}]'
        fake=Fake()
        answer=self.assistant.ask('插件安装按钮灰色怎么办？',Conversation(),fake)
        self.assertEqual(fake.calls,2)
        self.assertNotIn('最常见',answer.text)

    def test_persistent_overclaim_is_not_displayed_as_success(self):
        class Fake:
            def __init__(self):self.calls=0
            def chat(fake,messages):
                fake.calls+=1
                return '保证恢复。[C99999]'
        fake=Fake()
        with self.assertRaises(AppError):self.assistant.ask('怎样恢复备份？',Conversation(),fake)
        self.assertEqual(fake.calls,2)

    def test_prompt_is_concise_and_old_topic_history_is_excluded(self):
        c=Conversation()
        c.commit('如何安装插件？','旧的插件结论')
        class Fake:
            def chat(fake,messages):
                self.assertNotIn('旧的插件结论',str(messages))
                evidence_message=next(m for m in messages if '【本轮参考文档' in m['content'])
                self.assertIn('300字',evidence_message['content'])
                identifier=re.search(r'\[(C\d+)\]',evidence_message['content']).group(1)
                return f'编码操作说明。[{identifier}]'
        self.assistant.ask('怎么转换成UTF-8？',c,Fake())


if __name__=='__main__':unittest.main()
