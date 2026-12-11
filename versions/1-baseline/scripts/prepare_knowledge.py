"""Fetch a reproducible official manual snapshot and build the bundled index."""
import concurrent.futures
import datetime
import hashlib
import json
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from npp_assistant.knowledge import build_index

PAGES = ['getting-started','user-interface','editing','files','encoding','searching','preferences','plugins','config-files','macros','views','session']

def get(url):
    request = urllib.request.Request(url,headers={'User-Agent':'NppManualAssistant-CourseProject'})
    import time
    for attempt in range(3):
        try:
            return urllib.request.urlopen(request,timeout=60).read()
        except Exception:
            if attempt==2:
                raise
            time.sleep(1)

def main():
    resources = ROOT/'resources'
    raw = resources/'originals'
    raw.mkdir(parents=True,exist_ok=True)
    revision = json.loads(get('https://api.github.com/repos/notepad-plus-plus/npp-usermanual/commits/master'))['sha']
    def download(page):
        url = f'https://raw.githubusercontent.com/notepad-plus-plus/npp-usermanual/{revision}/content/docs/{page}.md'
        data = get(url)
        (raw/f'{page}.md').write_bytes(data)
        return dict(page=page,url=f'https://npp-user-manual.org/docs/{page}/',raw_url=url,
            sha256=hashlib.sha256(data).hexdigest())
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
        pages = list(pool.map(download,PAGES))
    # Retain original license exactly as provided by the repository.
    license_data = get(f'https://raw.githubusercontent.com/notepad-plus-plus/npp-usermanual/{revision}/content/docs/license.md')
    (resources/'MANUAL-LICENSE.txt').write_bytes(license_data)
    manifest = dict(collected_at=datetime.datetime.now(datetime.timezone.utc).isoformat(),
        repository='https://github.com/notepad-plus-plus/npp-usermanual',revision=revision,
        software_version='未锁定单一软件版本；使用时请核对原文的版本条件',pages=pages)
    (resources/'sources.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2),'utf-8')
    # Original sections are indexed separately, preserving headings and provenance.
    official = resources/'official_docs'
    official.mkdir(exist_ok=True)
    for p in pages:
        text=(raw/(p['page']+'.md')).read_text('utf-8')
        if text.startswith('---'):
            text=text.split('---',2)[-1]
        (official/(p['page']+'.md')).write_text(f"# Official manual: {p['page']}\n来源：{p['url']}\n\n{text}",'utf-8')
    # The public index combines reviewed Chinese guides and official English chapters.
    from rebuild_index import rebuild
    result=rebuild()
    print(f"Official revision: {revision}; indexed chunks: {len(result['chunks'])}")

if __name__=='__main__':
    main()
