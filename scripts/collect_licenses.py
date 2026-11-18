import importlib.metadata as metadata
import shutil
import sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
PACKAGES=['PySide6-Essentials','shiboken6','httpx','httpcore','anyio','certifi','h11','idna','typing_extensions',
    'pyinstaller','pyinstaller-hooks-contrib','altgraph','packaging','pefile','pywin32-ctypes','setuptools']
target=ROOT/'third_party_licenses'
target.mkdir(exist_ok=True)
lock=[]
for name in PACKAGES:
    dist=metadata.distribution(name)
    lock.append(f'{name}=={dist.version}')
    copied=0
    for file in dist.files or []:
        if any(s in file.name.lower() for s in ('license','copying','copyright')) and '..' not in file.parts:
            source=Path(dist.locate_file(file))
            if source.is_file():
                out=target/name/Path(str(file))
                out.parent.mkdir(parents=True,exist_ok=True)
                shutil.copy2(source,out)
                copied+=1
    if not copied:
        (target/f'{name}-metadata.txt').write_text(dist.metadata.as_string(),'utf-8')
python_license=Path(sys.base_prefix)/'LICENSE.txt'
if python_license.exists():shutil.copy2(python_license,target/'Python-LICENSE.txt')
(ROOT/'requirements-lock.txt').write_text('\n'.join(lock)+'\n','utf-8')
print('Collected licenses for',len(PACKAGES),'distributions')
