"""No-network packaged runtime check; used by release verification."""
import json
import time
from pathlib import Path
from PySide6.QtCore import QTimer, QCoreApplication,QEvent
from PySide6.QtGui import QFontDatabase,QFont
from .ui import create_application,Window
from . import __version__
from .credentials import protect_key, restore_key

def run(destination):
    destination=Path(destination)
    destination.mkdir(parents=True,exist_ok=True)
    app=create_application()
    for name in ('msyh.ttc','msyhbd.ttc'):
        path=Path('C:/Windows/Fonts')/name
        if path.exists():QFontDatabase.addApplicationFont(str(path))
    app.setFont(QFont('Microsoft YaHei',10))
    window=Window()
    # Test the packaged Windows crypto API without touching the user's settings.
    dummy='offline-self-test-key'
    endpoint='https://selftest.invalid/v1'
    protected=protect_key(dummy,endpoint)
    credential_roundtrip=dummy not in protected and restore_key(protected,endpoint)==dummy
    portable_startup=window.using_demo and window.key==dummy and window.settings.base_url==endpoint
    window.show()
    window.preview.setChecked(True)
    window.input.setPlainText('如何安装插件？')
    window.send()
    timer=QTimer()
    start=time.monotonic()
    result={}
    def check():
        if window.job is not None and time.monotonic()-start<10:
            return
        from .conversation import Conversation
        class NoModelCall:
            def chat(self,messages):
                raise AssertionError('Unknown plugin must be blocked before API')
        boundary=window.assistant.ask('NppQuantumCloud 插件怎么安装？',Conversation(),NoModelCall())
        guarded='无法确认' in boundary.text and not boundary.sources
        clarification=window.assistant.ask('那个怎么设置？',Conversation(),NoModelCall())
        clarified=clarification.kind=='clarification' and '具体' in clarification.text and bool(clarification.request_id) and clarification.generation_calls==0
        conversation=Conversation()
        conversation.commit('NppQuantumCloud 插件怎么安装？','无法确认')
        switched='NppQuantumCloud' not in conversation.retrieval_query('那怎么把文件转成UTF-8？')
        conversation.commit('那怎么把文件转成UTF-8？','选择转为 UTF-8。')
        resume='刚才那个插件的安装按钮灰了怎么办？'
        recalled=(conversation.context_questions(resume)==['NppQuantumCloud 插件怎么安装？']
                  and [m['content'] for m in conversation.history(resume)]==['NppQuantumCloud 插件怎么安装？','无法确认'])
        reviewed=False
        if window.sources:
            citation=f"[{window.sources[0]['id']}]"
            draft='在 File 菜单安装插件。'+citation
            final='打开 Plugins 菜单中的 Plugins Admin。'+citation
            class ReviewModel:
                def __init__(self):
                    self.calls=[]
                def chat(self,messages):
                    self.calls.append(messages)
                    return draft if len(self.calls)==1 else final
            model=ReviewModel()
            answer=window.assistant.ask('如何安装插件？',Conversation(),model)
            reviewed=(len(model.calls)==2 and model.calls[1][-2]['content']==draft
                      and answer.generation_calls==2 and answer.text==final)
        passed=bool(window.sources) and '不是模型回答' in window.latest and guarded and clarified and switched and recalled and credential_roundtrip and reviewed
        result.update(version=__version__,passed=passed,chunks=len(window.knowledge['chunks']),sources=len(window.sources),plugin_boundary_pass=guarded,
                      clarification_pass=clarified,topic_switch_pass=switched,topic_recall_pass=recalled,credential_roundtrip_pass=credential_roundtrip,
                      portable_startup_pass=portable_startup,model_review_pass=reviewed,
                      mode='offline retrieval, local routing and simulated model review; no API',frozen=bool(getattr(__import__('sys'),'frozen',False)))
        (destination/'runtime-check.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),'utf-8')
        window.grab().save(str(destination/'runtime-preview.png'))
        timer.stop()
        window.close()
        app.quit()
    timer.timeout.connect(check)
    timer.start(100)
    app.exec()
    window.deleteLater()
    QCoreApplication.sendPostedEvents(None,QEvent.Type.DeferredDelete)
    return 0 if result.get('passed') else 1
