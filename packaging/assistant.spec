from pathlib import Path
import os
import ast
root = Path(SPECPATH).parent
version_tree=ast.parse((root/'npp_assistant'/'__init__.py').read_text('utf-8'))
version=next(ast.literal_eval(node.value) for node in version_tree.body
             if isinstance(node,ast.Assign) and any(isinstance(t,ast.Name) and t.id=='__version__' for t in node.targets))
analysis = Analysis([str(root/'app.py')], pathex=[str(root)],
    binaries=[], datas=[(str(root/'resources'),'resources'),(str(root/'third_party_licenses'),'third_party_licenses')],
    hiddenimports=[], hookspath=[], hooksconfig={}, runtime_hooks=[],
    excludes=['PySide6.QtWebEngineCore','PySide6.QtWebEngineWidgets','PySide6.QtPdf','PySide6.QtQml','PySide6.QtQuick'],
    noarchive=False)
# Qt 6.12 on Windows uses the OS ICU API with unversioned exports.
# PATH may contain Poppler's unrelated ICU build (exports suffixed _78).
# Do not shadow Windows 11's system ICU with a third-party copy.
analysis.binaries = [entry for entry in analysis.binaries
    if Path(entry[0]).name.lower() not in ('icuuc.dll','icudt78.dll')]
pyz = PYZ(analysis.pure)
exe = EXE(pyz, analysis.scripts, analysis.binaries, analysis.datas, [],
    name=f'NotepadManualAssistant_v{version}', debug=False, bootloader_ignore_signals=False,
    strip=False, upx=False, console=bool(os.environ.get('NPP_BUILD_CONSOLE')), disable_windowed_traceback=False)
