import hashlib
import json
import re
from pathlib import Path
from .config import ROOT

RESOURCE_DIR = ROOT / 'resources'

def document_paths(docs):
    docs=Path(docs)
    paths=list(docs.glob('*.md'))
    if docs.name=='docs':
        paths += list((docs.parent/'official_docs').glob('*.md'))
    return sorted(paths)

def fingerprint(docs):
    digest = hashlib.sha256()
    for path in document_paths(docs):
        digest.update(path.name.encode())
        digest.update(path.read_bytes())
    return digest.hexdigest()

def build_index(docs, target):
    docs = Path(docs)
    chunks = []
    for path in document_paths(docs):
        text = path.read_text('utf-8')
        source = re.search(r'^来源：\s*(https://\S+)', text, re.M)
        url = source.group(1) if source else ''
        headings = []
        body = []
        fence = None
        def flush():
            content = '\n'.join(body).strip()
            if content:
                local_source=re.search(r'^来源：\s*(https://\S+)',content,re.M)
                chunks.append(dict(id=f'C{len(chunks)+1:04}', file=path.name,
                    title=' / '.join(headings), text=content, source=local_source.group(1) if local_source else url))
            body.clear()
        for line in text.splitlines():
            marker=re.match(r'^\s*(`{3,}|~{3,})',line)
            if marker:
                if fence is None:
                    fence=marker.group(1)[0]
                elif marker.group(1)[0]==fence:
                    fence=None
                body.append(line)
                continue
            if fence:
                body.append(line)
                continue
            heading = re.match(r'^(#{1,6})\s+(.+)', line)
            if heading:
                flush()
                level = len(heading.group(1))
                headings[:] = headings[:level-1] + [heading.group(2)]
            else:
                body.append(line)
                # Split only at paragraph boundaries; never truncate a paragraph/table.
                if not line.strip() and sum(map(len, body)) > 2200:
                    flush()
        flush()
    if not chunks:
        raise ValueError('知识库为空，请重新整理文档。')
    from .retrieval import Retriever
    result = dict(schema=2, fingerprint=fingerprint(docs), chunks=chunks,lexical=Retriever(chunks).serialize())
    target = Path(target)
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_suffix('.tmp')
    temporary.write_text(json.dumps(result, ensure_ascii=False, indent=2), 'utf-8')
    temporary.replace(target)
    return result

def load_knowledge():
    docs = RESOURCE_DIR / 'docs'
    expected = fingerprint(docs)
    try:
        data = json.loads((RESOURCE_DIR / 'index.json').read_text('utf-8'))
        if data['schema'] != 2 or data['fingerprint'] != expected or not data['chunks']:
            raise ValueError('索引已过期')
        for chunk in data['chunks']:
            if not all(key in chunk for key in ('id','file','title','text','source')):
                raise ValueError('索引格式错误')
        from .retrieval import Retriever
        Retriever(data['chunks'],data['lexical'])
        return data
    except (OSError, ValueError, KeyError, TypeError):
        # User cache is writable even when the application lives in Program Files.
        from .config import DATA_DIR
        return build_index(docs, DATA_DIR / 'index.json')
