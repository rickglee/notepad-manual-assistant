import time
import unittest
from pathlib import Path
import tempfile
from unittest.mock import patch
from PySide6.QtTest import QTest
from PySide6.QtCore import QCoreApplication,QEvent
from PySide6.QtWidgets import QMessageBox
from npp_assistant.config import Settings
from npp_assistant.demo_profile import PROFILE_NAME
from npp_assistant.ui import create_application, SettingsDialog, Window
from npp_assistant.qa import Answer
from npp_assistant.diagnostics import AppError
from npp_assistant.llm import ProbeResult

class UiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app=create_application()

    def setUp(self):
        self.window=Window()
        self.window.show()
        QTest.qWait(30)

    def wait_job(self):
        deadline=time.monotonic()+5
        while self.window.job is not None and time.monotonic()<deadline:
            QTest.qWait(20)
        self.assertIsNone(self.window.job)

    def tearDown(self):
        self.wait_job()
        self.window.close()
        self.window.deleteLater()
        QCoreApplication.sendPostedEvents(None,QEvent.Type.DeferredDelete)
        QTest.qWait(10)

    def test_empty_input(self):
        self.window.send()
        self.assertIn('3000',self.window.status.text())

    def test_draft_survives_previous_answer(self):
        self.window.preview.setChecked(True)
        self.window.input.setPlainText('如何安装插件？')
        self.window.send()
        self.window.input.setPlainText('如何转换文件编码？')
        self.wait_job()
        self.assertEqual(self.window.input.toPlainText(),'如何转换文件编码？')

    def test_dialog_exports_only_after_confirmation_and_window_restores(self):
        folder=Path(self.enterContext(tempfile.TemporaryDirectory()))
        target=folder / PROFILE_NAME
        self.enterContext(patch('npp_assistant.ui.profile_path', return_value=target))
        self.enterContext(patch('npp_assistant.config.DATA_DIR', folder / 'fresh-user'))
        settings=Settings('https://example.test/v1', 'demo-model')
        dummy='offline-fake-demo-key'
        dialog=SettingsDialog(settings,dummy,self.window)
        with patch.object(QMessageBox,'question',return_value=QMessageBox.StandardButton.No):
            dialog.export_demo_profile()
        self.assertFalse(target.exists())
        with patch.object(QMessageBox,'question',return_value=QMessageBox.StandardButton.Yes), \
                patch.object(QMessageBox,'information'):
            dialog.export_demo_profile()
        new_window=Window()
        self.addCleanup(new_window.deleteLater)
        self.assertTrue(new_window.using_demo)
        self.assertEqual(new_window.settings,settings)
        self.assertTrue(new_window.key == dummy)
        self.assertIn('已载入演示配置',new_window.status.text())
        self.assertFalse((folder / 'fresh-user' / 'settings.json').exists())

    def test_saving_session_adjustments_does_not_persist_portable_credentials(self):
        folder=Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch('npp_assistant.config.DATA_DIR', folder))
        settings=Settings('https://example.test/v1', 'demo-model')
        dummy='offline-fake-demo-key'
        dialog=SettingsDialog(settings,dummy,self.window,using_demo=True)
        self.assertFalse(dialog.remember.isEnabled())
        dialog.accept()
        self.assertTrue(dialog.session_key == dummy)
        self.assertFalse((folder / 'settings.json').exists())

    def test_error_can_be_copied(self):
        message='连接失败（HTTP 402）\n平台错误码：30001\n平台原因（已脱敏）：Balance insufficient'
        self.window.handle_error(message)
        self.window.copy_button.click()
        self.assertEqual(self.app.clipboard().text(),message)

    def test_connection_shows_progress_and_success(self):
        self.window.key='test-key'
        def probe(client):
            time.sleep(0.08)
            return ProbeResult('连接成功，已收到模型回答正文。',True)
        with patch('npp_assistant.ui.ModelClient.probe',probe):
            self.window.test_button.click()
            self.assertTrue(self.window.probe_dialog.isVisible())
            self.assertIn('已等待',self.window.status.text())
            self.assertEqual(self.window.test_button.text(),'测试中…')
            self.wait_job()
        self.assertIn('连接成功',self.window.probe_text.toPlainText())
        self.assertTrue(self.window.test_button.isEnabled())
        self.assertFalse(self.window.probe_timer.isActive())

    def test_connection_error_visible_and_copyable(self):
        self.window.key='test-key'
        with patch('npp_assistant.ui.ModelClient.probe',side_effect=AppError('HTTP 402 平台原因：Balance insufficient')):
            self.window.test_connection()
            self.wait_job()
        self.assertEqual(self.window.probe_label.text(),'连接失败')
        self.window.probe_copy.click()
        self.assertIn('HTTP 402',self.app.clipboard().text())
        self.assertTrue(self.window.probe_dialog.isVisible())

    def test_configure_then_probe_starts_automatically(self):
        def configure():
            self.window.key='new-test-key'
        with patch.object(self.window,'configure',configure),patch('npp_assistant.ui.ModelClient.probe',return_value=ProbeResult('连接成功，已收到模型回答正文。',True)):
            self.window.test_connection()
            self.wait_job()
        self.assertIn('连接成功',self.window.latest)

    def test_probe_result_survives_new_chat(self):
        self.window.key='test-key'
        def probe(client):
            time.sleep(0.08)
            return ProbeResult('连接成功，已收到模型回答正文。',True)
        with patch('npp_assistant.ui.ModelClient.probe',probe):
            self.window.test_connection()
            self.window.new_chat()
            self.wait_job()
        self.assertIn('连接成功',self.window.probe_text.toPlainText())
        self.assertEqual(self.window.transcript,[])

    def test_probe_without_answer_is_warning_not_success(self):
        self.window.key='test-key'
        with patch('npp_assistant.ui.ModelClient.probe',return_value=ProbeResult('API 已响应，但正文尚未验证。',False)):
            self.window.test_connection()
            self.wait_job()
        self.assertEqual(self.window.probe_label.text(),'API 已响应，正文待验证')

    def test_preview_and_source(self):
        self.window.preview.setChecked(True)
        self.window.input.setPlainText('如何安装插件？')
        self.window.send()
        self.wait_job()
        self.assertTrue(self.window.sources)
        self.assertIn('不是模型回答',self.window.latest)
        self.assertIn('https://npp-user-manual.org',self.window.source_text.toPlainText())
        self.assertEqual(self.window.conversation.messages,[])

    def test_new_session_ignores_late_result(self):
        def action(status):
            time.sleep(0.08)
            return Answer('old',[])
        self.window.start_job(action,lambda result:self.window.transcript.append(('助手',result.text)))
        self.window.new_chat()
        self.wait_job()
        self.assertEqual(self.window.transcript,[])

    def test_duplicate_request_blocked(self):
        self.window.start_job(lambda status:time.sleep(0.08),lambda result:None)
        job=self.window.job
        self.window.input.setPlainText('如何安装插件')
        self.window.send()
        self.assertIs(self.window.job,job)

    def test_close_waits_for_job(self):
        self.window.start_job(lambda status:time.sleep(0.08),lambda result:None)
        self.window.close()
        self.assertTrue(self.window.pending_close)
        self.wait_job()
        self.assertFalse(self.window.isVisible())

    def test_local_clarification_has_accurate_status_and_no_network(self):
        self.window.key='test-key'
        self.window.input.setPlainText('那个怎么设置？')
        with patch('npp_assistant.ui.ModelClient.chat',side_effect=AssertionError('must not call API')):
            self.window.send()
            self.wait_job()
        self.assertIn('未调用 API',self.window.status.text())
        self.assertIn('具体',self.window.latest)
        self.assertEqual(len(self.window.conversation.messages),2)

if __name__=='__main__':unittest.main()
