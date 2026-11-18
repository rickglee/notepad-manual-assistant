import sys
import time
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from PySide6.QtTest import QTest
from PySide6.QtGui import QFontDatabase,QFont
from npp_assistant.ui import create_application, Window
app=create_application()
QFontDatabase.addApplicationFont('C:/Windows/Fonts/msyh.ttc')
QFontDatabase.addApplicationFont('C:/Windows/Fonts/msyhbd.ttc')
app.setFont(QFont('Microsoft YaHei',10))
window=Window()
window.show()
window.preview.setChecked(True)
window.input.setPlainText('如何删除包含空格和制表符的空白行？')
window.send()
deadline=time.monotonic()+5
while window.job is not None and time.monotonic()<deadline:
    QTest.qWait(20)
QTest.qWait(100)
target=ROOT/'reports'/'界面预览.png'
target.parent.mkdir(exist_ok=True)
window.grab().save(str(target))
window.close()
print('Screenshot saved')
