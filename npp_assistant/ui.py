import html
import json
import sys
import uuid
import time
from pathlib import Path
from PySide6.QtCore import Qt, QThread, Signal, QUrl, QCoreApplication, QEvent, QTimer
from PySide6.QtGui import QDesktopServices, QFont, QKeySequence, QShortcut
from PySide6.QtWidgets import (QApplication,QMainWindow,QWidget,QVBoxLayout,QHBoxLayout,QLabel,
    QPushButton,QTextBrowser,QPlainTextEdit,QSplitter,QListWidget,QLineEdit,QDialog,QFormLayout,
    QSpinBox,QDialogButtonBox,QMessageBox,QCheckBox)
from .config import Settings, ROOT
from .credentials import normalize_key
from .demo_profile import DemoProfile, PROFILE_NAME, profile_path
from .knowledge import load_knowledge
from .retrieval import Retriever
from .conversation import Conversation
from .llm import ModelClient
from .qa import Assistant, Answer
from .diagnostics import AppError, logger, operation, log_event
from . import __version__

class SafeBrowser(QTextBrowser):
    def __init__(self):
        super().__init__()
        self.setOpenExternalLinks(False)
        self.setOpenLinks(False)

    def loadResource(self, resource_type, url):
        # No remote images or local file references from model-generated Markdown.
        return None

class SettingsDialog(QDialog):
    def __init__(self, settings, key, parent=None, *, remembered=False, using_demo=False):
        super().__init__(parent)
        self.original_url = settings.base_url.rstrip('/')
        self.original_key = key
        self.using_demo = using_demo
        self.setWindowTitle('API 设置')
        self.resize(560,380)
        layout=QVBoxLayout(self)
        note=QLabel('提问时，问题、近期对话和相关文档会发送给下方服务商。请确认服务地址。')
        note.setWordWrap(True)
        layout.addWidget(note)
        form=QFormLayout()
        self.key=QLineEdit(key)
        self.key.setEchoMode(QLineEdit.EchoMode.Password)
        self.base=QLineEdit(settings.base_url)
        self.model=QLineEdit(settings.model)
        self.timeout=QSpinBox()
        self.timeout.setRange(5,180)
        self.timeout.setValue(settings.timeout)
        self.remember=QCheckBox('记住 API Key（Windows 当前用户加密）')
        self.remember.setEnabled(sys.platform=='win32' and not using_demo)
        self.remember.setChecked(remembered)
        form.addRow('API Key',self.key)
        form.addRow('HTTPS 服务地址',self.base)
        form.addRow('模型名称',self.model)
        form.addRow('超时（秒）',self.timeout)
        form.addRow(self.remember)
        layout.addLayout(form)
        hint=QLabel('模型名请按服务商当前可用列表填写。硅基流动测试仅查询模型列表；其他平台测试会发送短生成请求，可能产生费用。')
        hint.setWordWrap(True)
        layout.addWidget(hint)
        if using_demo:
            demo_hint=QLabel('保存只应用到当前会话。要更新下次启动时的演示设置，请重新导出。')
            demo_hint.setWordWrap(True)
            layout.addWidget(demo_hint)
        buttons=QDialogButtonBox(QDialogButtonBox.StandardButton.Save|QDialogButtonBox.StandardButton.Cancel)
        export=buttons.addButton('导出演示配置…',QDialogButtonBox.ButtonRole.ActionRole)
        export.clicked.connect(self.export_demo_profile)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def current_credentials(self):
        settings=Settings(self.base.text().strip().rstrip('/'),self.model.text().strip(),self.timeout.value())
        settings.validate()
        key=normalize_key(self.key.text())
        if key and key==self.original_key and settings.base_url!=self.original_url:
            self.key.clear()
            self.remember.setChecked(False)
            raise ValueError('服务地址已更改，请填写新服务对应的 API Key。')
        return settings,key

    def export_demo_profile(self):
        try:
            profile=DemoProfile(*self.current_credentials())
            target=profile_path()
            if QMessageBox.question(
                self,'导出演示配置',
                f'程序将在 EXE 同目录写入 {PROFILE_NAME}，并覆盖同名文件。\n\n'
                '配置文件以明文保存 API Key。拿到该文件的人可以读取密钥并使用你的账户额度。'
                '请只将它拷到你控制的电脑或 U 盘。确定导出吗？',
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            ) != QMessageBox.StandardButton.Yes:
                return
            profile.export(target)
        except ValueError as exc:
            QMessageBox.warning(self,'导出失败',str(exc))
            return
        except OSError:
            QMessageBox.warning(self,'导出失败','无法写入程序目录。请先把演示包完整解压到可写的文件夹。')
            return
        QMessageBox.information(
            self,'演示配置已导出',
            f'{PROFILE_NAME} 已保存在程序同目录。请把 PPT、EXE 和该配置文件一起复制。'
            '启动后的状态栏会显示「已载入演示配置」。',
        )

    def accept(self):
        try:
            self.value,key=self.current_credentials()
            self.saved_key=bool(key and self.remember.isEnabled() and self.remember.isChecked())
            if not self.using_demo:
                self.value.save(remember_key=key if self.saved_key else None)
            self.session_key=key
        except (ValueError,OSError) as exc:
            QMessageBox.warning(self,'设置未保存',str(exc))
            return
        super().accept()

class Job(QThread):
    state=Signal(str)
    result=Signal(object)
    error=Signal(str)

    def __init__(self, action, parent=None):
        super().__init__(parent)
        self.action=action

    def run(self):
        with operation('job') as request_id:
            try:
                self.result.emit(self.action(self.state.emit))
            except AppError as exc:
                log_event('job.failed',error_code=exc.code)
                self.error.emit(f'{exc}\n诊断编号：{request_id}')
            except Exception as exc:
                log_event('job.failed',error_type=type(exc).__name__)
                self.error.emit(f'处理失败，请检查知识库、配置和诊断日志后重试。\n诊断编号：{request_id}')

class Window(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(f'Notepad++ 手册助手 · {__version__} 工程化版')
        self.resize(1160,800)
        self.setMinimumSize(850,620)
        self.demo_error=''
        try:
            demo=DemoProfile.load(profile_path())
        except ValueError as exc:
            self.demo_error=str(exc)
            demo=None
        self.using_demo=demo is not None
        if demo:
            self.settings,self.key=demo.settings,demo.api_key
        else:
            self.settings=Settings.load()
            self.key='' if self.demo_error else self.settings.load_remembered_key()
        self.key_remembered=bool(self.key) and not self.using_demo
        self.conversation=Conversation()
        self.session=uuid.uuid4().hex
        self.job=None
        self.pending_close=False
        self.transcript=[]
        self.sources=[]
        self.latest=''
        self.probe_dialog=None
        self.probe_active=False
        self.probe_timer=QTimer(self)
        self.probe_timer.timeout.connect(self.update_probe_status)
        self.knowledge_error=''
        try:
            self.knowledge=load_knowledge()
            self.assistant=Assistant(Retriever(self.knowledge['chunks'],self.knowledge['lexical']))
        except Exception:
            self.knowledge={'chunks':[]}
            self.assistant=None
            self.knowledge_error='知识库加载失败，请重新解压完整发布包，或运行索引重建脚本。'
        central=QWidget()
        self.setCentralWidget(central)
        layout=QVBoxLayout(central)
        layout.setContentsMargins(24,20,24,18)
        header=QHBoxLayout()
        brand=QLabel('Notepad ++  /  手册助手')
        brand.setObjectName('brand')
        header.addWidget(brand)
        header.addStretch()
        self.new_button=QPushButton('新建对话')
        self.config_button=QPushButton('API 设置')
        self.test_button=QPushButton('测试连接')
        info=QPushButton('知识库信息')
        for b in (self.new_button,self.config_button,self.test_button,info):
            header.addWidget(b)
        layout.addLayout(header)
        subtitle=QLabel('查阅官方手册 · 支持连续追问 · 答案附来源')
        subtitle.setObjectName('muted')
        layout.addWidget(subtitle)
        split=QSplitter(Qt.Orientation.Horizontal)
        left=QWidget()
        l=QVBoxLayout(left)
        l.setContentsMargins(0,10,8,0)
        self.chat=SafeBrowser()
        self.chat.setObjectName('chat')
        l.addWidget(self.chat)
        compose=QLabel('你的问题  ·  Ctrl+Enter 发送')
        l.addWidget(compose)
        self.input=QPlainTextEdit()
        self.input.setPlaceholderText('例如：如何删除包含空格的空白行？')
        self.input.setMaximumHeight(105)
        l.addWidget(self.input)
        actions=QHBoxLayout()
        self.preview=QCheckBox('仅检索文档（不调用 API）')
        self.copy_button=QPushButton('复制回答')
        self.send_button=QPushButton('发送问题')
        self.send_button.setObjectName('primary')
        actions.addWidget(self.preview)
        actions.addStretch()
        actions.addWidget(self.copy_button)
        actions.addWidget(self.send_button)
        l.addLayout(actions)
        right=QWidget()
        r=QVBoxLayout(right)
        r.setContentsMargins(8,10,0,0)
        r.addWidget(QLabel('本轮参考资料'))
        self.source_list=QListWidget()
        self.source_list.setWordWrap(True)
        self.source_list.setMaximumHeight(190)
        r.addWidget(self.source_list)
        self.source_text=QPlainTextEdit()
        self.source_text.setReadOnly(True)
        self.source_text.setPlaceholderText('提问后，在这里核对文档原文与回答依据。')
        r.addWidget(self.source_text)
        self.open_source=QPushButton('在浏览器打开官方来源')
        self.open_source.setEnabled(False)
        r.addWidget(self.open_source)
        split.addWidget(left)
        split.addWidget(right)
        split.setSizes([740,370])
        layout.addWidget(split,1)
        key_status=self.demo_error or (
            '已载入演示配置' if self.using_demo else
            '已加载本机保存的 Key' if self.key_remembered else 'Key 尚未配置'
        )
        self.status=QLabel(self.knowledge_error or f"就绪 · 已加载 {len(self.knowledge['chunks'])} 个知识片段 · {key_status}")
        self.status.setWordWrap(True)
        self.status.setObjectName('muted')
        layout.addWidget(self.status)
        self.new_button.clicked.connect(self.new_chat)
        self.config_button.clicked.connect(self.configure)
        self.test_button.clicked.connect(self.test_connection)
        self.send_button.clicked.connect(self.send)
        self.copy_button.clicked.connect(lambda:QApplication.clipboard().setText(self.latest))
        self.source_list.currentRowChanged.connect(self.show_source)
        self.open_source.clicked.connect(self.browse_source)
        info.clicked.connect(self.show_info)
        self.shortcut=QShortcut(QKeySequence('Ctrl+Return'),self)
        self.shortcut.activated.connect(self.send)
        self.render()

    def render(self):
        if not self.transcript:
            welcome='**演示模式已就绪**。可以直接提问。' if self.using_demo and self.key else (
                '打开 API 设置配置 Key。也可以勾选“仅检索文档”先体验本地搜索。'
            )
            self.chat.setMarkdown('## 你好，今天想了解哪个功能？\n\n可以问我文件编码、查找替换、快捷键或插件安装。\n\n回答会参考本地手册，并提供来源供你核对。\n\n'+welcome)
        else:
            content='\n\n---\n\n'.join('### '+role+'\n\n'+html.escape(text) for role,text in self.transcript)
            self.chat.setMarkdown(content)
            self.chat.verticalScrollBar().setValue(self.chat.verticalScrollBar().maximum())

    def configure(self):
        dialog=SettingsDialog(self.settings,self.key,self,remembered=self.key_remembered,using_demo=self.using_demo)
        if dialog.exec():
            self.settings=dialog.value
            self.key=dialog.session_key
            self.key_remembered=dialog.saved_key
            if self.using_demo:
                self.status.setText('当前会话已应用新设置。下次启动仍会读取演示配置。')
                self.render()
                return
            if self.key_remembered:
                self.status.setText('API 配置和 Key 已为当前 Windows 用户保存。')
            elif self.key:
                self.status.setText('API 配置已保存，Key 仅在本次运行有效。')
            else:
                self.status.setText('API 配置已保存，已清除保存的 Key。')

    def new_chat(self):
        self.session=uuid.uuid4().hex
        self.conversation=Conversation()
        self.transcript=[]
        self.latest=''
        self.set_sources([])
        self.render()
        self.status.setText('新对话已建立。' + ('旧请求结束后可发送新问题。' if self.job else ''))

    def set_sources(self,sources):
        self.sources=sources
        self.source_list.clear()
        self.source_text.clear()
        self.open_source.setEnabled(False)
        for source in sources:
            self.source_list.addItem(f"[{source['id']}] {source['title']}")
        if sources:
            self.source_list.setCurrentRow(0)

    def show_source(self,row):
        if 0<=row<len(self.sources):
            source=self.sources[row]
            self.source_text.setPlainText(f"文件：{source['file']}\n来源：{source['source']}\n\n{source['text']}")
            self.open_source.setEnabled(True)

    def browse_source(self):
        row=self.source_list.currentRow()
        if 0<=row<len(self.sources):
            url=QUrl(self.sources[row]['source'])
            if url.scheme()=='https' and url.host() in ('npp-user-manual.org','www.npp-user-manual.org'):
                QDesktopServices.openUrl(url)

    def show_info(self):
        try:
            data=json.loads((ROOT/'resources'/'sources.json').read_text('utf-8'))
            info=f"片段：{len(self.knowledge['chunks'])}\n官方章节：{len(data['pages'])}\n采集时间：{data['collected_at']}\n原文版本：{data['revision']}\n\n中文说明为课程项目整理，英文官方原文随附。请核对具体软件版本。"
        except (OSError,ValueError,KeyError):
            info=self.knowledge_error or '知识库来源清单不可用。'
        QMessageBox.information(self,'知识库信息',info)

    def start_job(self,action,success,session_bound=True):
        self.send_button.setEnabled(False)
        self.test_button.setEnabled(False)
        self.config_button.setEnabled(False)
        self.job=Job(action,self)
        token=self.session
        self.job.state.connect(lambda text:self.status.setText(text) if not session_bound or token==self.session else None)
        self.job.result.connect(lambda result:success(result) if not session_bound or token==self.session else None)
        self.job.error.connect(lambda message:self.handle_error(message) if not session_bound or token==self.session else None)
        self.job.finished.connect(self.job_finished)
        self.job.start()

    def job_finished(self):
        old=self.job
        self.job=None
        if old:
            old.deleteLater()
        self.send_button.setEnabled(True)
        self.test_button.setEnabled(True)
        self.test_button.setText('测试连接')
        self.config_button.setEnabled(True)
        if self.pending_close:
            self.close()

    def handle_error(self,message):
        if self.probe_active:
            self.finish_probe(message,False)
            return
        self.latest=message
        self.status.setText(message)
        self.transcript.append(('提示',message))
        self.render()

    def send(self):
        if self.job:
            return
        submitted_text=self.input.toPlainText()
        question=submitted_text.strip()
        if not question or len(question)>3000:
            self.status.setText('请输入 1～3000 个字符的问题。')
            return
        if not self.assistant:
            self.status.setText(self.knowledge_error)
            return
        preview=self.preview.isChecked()
        if not preview and not self.key:
            self.status.setText('请先填写 API Key，或勾选“仅检索文档”。')
            self.configure()
            return
        self.transcript.append(('你',question))
        self.set_sources([])
        self.render()
        conversation=self.conversation
        def success(answer):
            self.latest=answer.text
            self.transcript.append(('文档检索' if preview else '手册助手',answer.text))
            self.set_sources(answer.sources)
            self.render()
            if self.input.toPlainText()==submitted_text:
                self.input.clear()
            if not preview:
                conversation.commit(question,answer.text)
            local_status={'clarification':'需要补充信息 · 本轮未调用 API。',
                          'insufficient':('资料不足 · 已完成模型自查。' if answer.generation_calls
                                          else '资料不足 · 本轮未调用 API。'),
                          'outside':'范围提示 · 本轮未调用 API。'}
            self.status.setText('仅展示检索片段，未调用 API。' if preview else
                                local_status.get(answer.kind,'回答完成 · 请结合右侧来源核对操作。'))
        if preview:
            def action(status):
                status('正在检索…')
                hits=self.assistant.retriever.search(conversation.retrieval_query(question))
                sources=[h['chunk'] for h in hits]
                text='以下是本地检索结果，**不是模型回答**。请在右侧查看原文。\n\n'+'\n'.join(f"- [{h['chunk']['id']}] {h['chunk']['title']}" for h in hits)
                return Answer(text if hits else '当前知识库未找到相关内容。',sources)
        else:
            client=ModelClient(self.settings,self.key)
            action=lambda status:self.assistant.ask(question,conversation,client,status)
        self.start_job(action,success)

    def test_connection(self):
        if self.job:
            self.status.setText('已有请求正在执行，请等待完成。')
            return
        if not self.key:
            self.configure()
            if not self.key:
                self.status.setText('未填写 Key，尚未开始连接测试。')
                return
        client=ModelClient(self.settings,self.key)
        if self.probe_dialog:
            self.probe_dialog.close()
            self.probe_dialog.deleteLater()
        self.probe_dialog=QDialog(self)
        self.probe_dialog.setWindowTitle('API 连接诊断')
        self.probe_dialog.resize(640,400)
        layout=QVBoxLayout(self.probe_dialog)
        self.probe_label=QLabel('正在测试连接…')
        layout.addWidget(self.probe_label)
        self.probe_text=QPlainTextEdit()
        self.probe_text.setReadOnly(True)
        from urllib.parse import urlparse
        metadata_only=urlparse(self.settings.base_url).hostname in ('api.siliconflow.cn','api-st.siliconflow.cn')
        mode='正在查询模型列表，不发送生成请求。' if metadata_only else '正在发送一条短测试请求，最多生成256个Token；会产生调用用量。'
        self.probe_text.setPlainText(f'服务地址：{self.settings.base_url}\n模型：{self.settings.model}\n\n{mode}\n本次测试超时上限按单次网络操作设置为 {min(15,self.settings.timeout)} 秒，不自动重试。')
        layout.addWidget(self.probe_text)
        buttons=QHBoxLayout()
        self.probe_copy=QPushButton('复制诊断信息')
        self.probe_copy.setEnabled(False)
        self.probe_copy.clicked.connect(lambda:QApplication.clipboard().setText(self.probe_text.toPlainText()))
        close=QPushButton('关闭窗口')
        close.clicked.connect(self.probe_dialog.close)
        buttons.addWidget(self.probe_copy)
        buttons.addStretch()
        buttons.addWidget(close)
        layout.addLayout(buttons)
        self.probe_active=True
        self.probe_started=time.monotonic()
        self.probe_token=self.session
        self.update_probe_status()
        self.probe_dialog.show()
        self.probe_timer.start(500)
        self.test_button.setText('测试中…')
        # A connection probe is not a chat result: do not suppress its final status
        # if the user starts a new conversation while it is in flight.
        self.start_job(lambda status:client.probe(),
            lambda result:self.finish_probe(result.text,result.verified,reachable=True,label=result.status),session_bound=False)

    def update_probe_status(self):
        elapsed=int(time.monotonic()-self.probe_started)
        text=f'正在测试连接… 已等待 {elapsed} 秒'
        self.probe_label.setText(text)
        self.status.setText(text)

    def finish_probe(self,message,success,reachable=False,label=''):
        self.probe_active=False
        self.probe_timer.stop()
        self.latest=message
        self.probe_label.setText(label or ('连接成功' if success else ('API 已响应，正文待验证' if reachable else '连接失败')))
        self.probe_text.setPlainText(message)
        self.probe_copy.setEnabled(True)
        if not self.pending_close:
            self.probe_dialog.show()
            self.probe_dialog.raise_()
        self.status.setText(message)
        if self.session==self.probe_token:
            self.transcript.append(('连接测试',message))
            self.render()

    def closeEvent(self,event):
        if self.job and self.job.isRunning():
            self.pending_close=True
            self.session=uuid.uuid4().hex
            self.status.setText('正在等待当前网络请求结束后关闭，请稍候…')
            event.ignore()
        else:
            event.accept()

def create_application():
    app=QApplication.instance() or QApplication(sys.argv)
    app.setApplicationName('Notepad++ 手册助手')
    app.styleHints().setColorScheme(Qt.ColorScheme.Light)
    app.setFont(QFont('Microsoft YaHei UI',10))
    app.setStyleSheet('''
    QMainWindow { background:#f3f6f7; }
    QDialog { background:#ffffff; }
    QSplitter::handle { background:#ffffff; }
    QLabel { color:#243542; }
    QLabel#brand { font-size:25px; font-weight:700; color:#123f38; padding:4px 0; }
    QLabel#muted { color:#60717a; padding:4px 0; }
    QPushButton { background:white; border:1px solid #ced9dd; border-radius:7px; padding:9px 14px; color:#263f46; }
    QPushButton:hover { background:#e8f1ee; }
    QPushButton:disabled { color:#99a6a8; background:#edf0f1; }
    QPushButton#primary { background:#176b54; color:white; border:none; font-weight:600; }
    QTextBrowser,QPlainTextEdit,QListWidget,QLineEdit,QSpinBox { background:white; color:#263940; border:1px solid #d8e0e3; border-radius:8px; padding:9px; selection-background-color:#c0dfd3; }
    QListWidget::item { padding:7px; }
    QListWidget::item:selected { background:#d7eae2; color:#164d3a; }
    QCheckBox { color:#46615d; }
    ''')
    return app

def main():
    app=create_application()
    window=Window()
    window.show()
    code=app.exec()
    window.deleteLater()
    QCoreApplication.sendPostedEvents(None,QEvent.Type.DeferredDelete)
    sys.exit(code)
