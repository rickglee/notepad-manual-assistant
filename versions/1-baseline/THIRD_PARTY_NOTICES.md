# Third-party notices

- Notepad++ User Manual: Copyright Don HO and contributors, GNU FDL 1.3 or later. See `resources/MANUAL-LICENSE.txt` and `resources/sources.json`.
- Python: Python Software Foundation License. https://docs.python.org/3/license.html
- PySide6 / Shiboken6 / Qt: applicable LGPLv3/GPL/commercial terms, component dependent. This project uses dynamically linked Qt Core/Gui/Widgets and LGPL-compatible Essentials components. https://doc.qt.io/qtforpython-6/licenses.html
- HTTPX / HTTPCore / AnyIO / H11 / IDNA / typing_extensions: see the exact installed distribution license files.
- certifi: Mozilla Public License 2.0.
- PyInstaller: GPL with bootloader exception permitting bundled applications. https://pyinstaller.org/en/stable/license.html

Exact dependency license files are collected under `third_party_licenses` in this source delivery. Qt libraries are dynamically loaded; source code and build configuration for this application are supplied so recipients can rebuild with a compatible replacement dependency. Corresponding dependency versions are pinned in `requirements-lock.txt`; upstream sources are available from the named projects and https://code.qt.io/pyside/ and https://code.qt.io/qt/ .
