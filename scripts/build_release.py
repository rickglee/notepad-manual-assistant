"""Windows release gate: lockfile, tests, evaluations, build, runtime and hashes."""
import argparse
import hashlib
from importlib.metadata import version as installed_version
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import tempfile

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from npp_assistant import __version__
from npp_assistant.config import Settings
from npp_assistant.demo_profile import DemoProfile, PROFILE_NAME
from npp_assistant.knowledge import load_knowledge
from npp_assistant.storage import atomic_json


def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def verify_manifest(path):
    manifest=json.loads(Path(path).read_text('utf-8'))
    if not isinstance(manifest,dict) or manifest.get('schema')!=1 or not isinstance(manifest.get('version'),str):
        raise ValueError('Invalid release manifest schema')
    base=Path(path).resolve().parent
    files=manifest.get('files')
    if not isinstance(files,dict) or not files:
        raise ValueError('Release inventory is empty')
    for name,digest in files.items():
        if not isinstance(name,str) or not isinstance(digest,str):
            raise ValueError('Invalid release inventory entry')
        target=(base/name).resolve()
        if not target.is_relative_to(base) or not target.is_file() or sha256(target)!=digest:
            raise ValueError('Release hash mismatch or unsafe inventory path: '+name)
    runtime=manifest.get('runtime')
    if (not isinstance(runtime,dict) or not runtime.get('passed') or not runtime.get('frozen')
            or runtime.get('version')!=manifest['version']):
        raise ValueError('Packaged runtime evidence missing')
    return manifest


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--verify-manifest',type=Path)
    parser.add_argument('--work-dir',type=Path,default=ROOT/'build')
    args=parser.parse_args()
    if args.verify_manifest:
        manifest=verify_manifest(args.verify_manifest)
        print('Release inventory verified:',manifest['version'])
        return
    if sys.platform!='win32' or platform.architecture()[0]!='64bit':
        raise SystemExit('Build on Windows x64.')
    dependencies={}
    for line in (ROOT/'requirements-lock.txt').read_text('utf-8').splitlines():
        if '==' not in line:continue
        name,wanted=line.split('==',1)
        actual=installed_version(name)
        if actual!=wanted:
            raise SystemExit(f'Dependency mismatch: {name}; install requirements-lock.txt first.')
        dependencies[name]=actual
    env=os.environ.copy()
    env['PYTHONIOENCODING']='utf-8'
    env['QT_QPA_PLATFORM']='offscreen'
    logs=[]
    def run(command):
        result=subprocess.run(command,cwd=ROOT,env=env,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,encoding='utf-8',errors='replace')
        logs.append(result.stdout)
        if result.returncode:
            (ROOT/'reports'/f'release-validation_v{__version__}.txt').write_text('\n'.join(logs),'utf-8')
            raise SystemExit(f'Release stopped at {command[1:]}; inspect release-validation log.')
    run([sys.executable,'-m','pip','check'])
    run([sys.executable,'scripts/run_tests.py'])
    run([sys.executable,'scripts/evaluate.py'])
    run([sys.executable,'scripts/evaluate_quality.py','--output','reports/quality_ci.json'])
    run([sys.executable,'scripts/check_evaluation.py'])
    (ROOT/'reports'/f'release-validation_v{__version__}.txt').write_text('\n'.join(logs),'utf-8')
    run([sys.executable,'-m','PyInstaller','packaging/assistant.spec','--distpath','release','--workpath',str(args.work_dir),'--noconfirm'])
    executable=ROOT/'release'/f'NotepadManualAssistant_v{__version__}.exe'
    with tempfile.TemporaryDirectory(prefix='npp-release-') as temporary:
        sandbox=Path(temporary)
        copied_executable=sandbox/'transferred'/executable.name
        copied_executable.parent.mkdir()
        shutil.copy2(executable,copied_executable)
        DemoProfile(Settings('https://selftest.invalid/v1','offline-test-model'), 'offline-self-test-key').export(
            copied_executable.with_name(PROFILE_NAME)
        )
        runtime_env=env.copy()
        runtime_env['PATH']=str(Path(os.environ.get('SystemRoot','C:/Windows'))/'System32')
        runtime_env.pop('PYTHONPATH',None)
        runtime_env.pop('PYTHONHOME',None)
        runtime_env['LOCALAPPDATA']=str(sandbox/'profile')
        result=subprocess.run([str(copied_executable),'--self-test',str(sandbox/'result')],cwd=sandbox,
                              env=runtime_env,timeout=60,creationflags=subprocess.CREATE_NO_WINDOW)
        if result.returncode:raise SystemExit('EXE self-test failed')
        runtime=json.loads((sandbox/'result/runtime-check.json').read_text('utf-8'))
        if (not runtime.get('passed') or not runtime.get('frozen') or
                not runtime.get('portable_startup_pass') or runtime.get('version')!=__version__):
            raise SystemExit('EXE runtime evidence failed')
    source=hashlib.sha256()
    for path in sorted([*ROOT.glob('npp_assistant/*.py'),ROOT/'requirements-lock.txt',ROOT/'packaging/assistant.spec']):
        source.update(path.relative_to(ROOT).as_posix().encode())
        source.update(path.read_bytes())
    manifest=dict(schema=1,version=__version__,python=platform.python_version(),platform=platform.platform(),
                  source_sha256=source.hexdigest(),commit=os.environ.get('GITHUB_SHA'),
                  dependencies=dependencies,document_fingerprint=load_knowledge()['fingerprint'],runtime=runtime,
                  files={executable.name:sha256(executable)},clean_windows_tested=False,signed=False)
    target=ROOT/'release'/f'manifest_v{__version__}.json'
    atomic_json(target,manifest)
    verify_manifest(target)
    atomic_json(ROOT/'reports'/f'release-manifest_v{__version__}.json',manifest)
    print(json.dumps(dict(version=__version__,runtime_passed=True,manifest=target.name),ensure_ascii=True))


if __name__=='__main__':main()
