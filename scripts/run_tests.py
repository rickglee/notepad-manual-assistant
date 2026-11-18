import os
import sys
import unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
suite=unittest.defaultTestLoader.discover(str(ROOT/'tests'))
result=unittest.TextTestRunner(verbosity=2).run(suite)
# Explicitly dispose Qt resources before interpreter shutdown.
from PySide6.QtWidgets import QApplication
app=QApplication.instance()
if app:
    app.closeAllWindows()
    app.processEvents()
sys.exit(0 if result.wasSuccessful() else 1)
