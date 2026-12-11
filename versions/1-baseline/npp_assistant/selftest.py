"""No-network packaged runtime check; used by release verification."""
import json
import time
from pathlib import Path
from PySide6.QtCore import QTimer, QCoreApplication,QEvent
from PySide6.QtGui import QFontDatabase,QFont
from .ui import create_application,Window

def run(destination):
    destination=Path(destination)
    destination.mkdir(parents=True,exist_ok=True)
    app=create_application()
    for name in ('msyh.ttc','msyhbd.ttc'):
        path=Path('C:/Windows/Fonts')/name
        if path.exists():QFontDatabase.addApplicationFont(str(path))
    app.setFont(QFont('Microsoft YaHei',10))
    window=Window()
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
        passed=bool(window.sources) and '不是模型回答' in window.latest and guarded
        result.update(passed=passed,chunks=len(window.knowledge['chunks']),sources=len(window.sources),plugin_boundary_pass=guarded,mode='offline retrieval and plugin boundary, no API',frozen=bool(getattr(__import__('sys'),'frozen',False)))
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
