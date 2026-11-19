import hashlib
import json
import re
import math
from collections import Counter
from pathlib import Path
from .config import ROOT
from .storage import atomic_json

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
    atomic_json(target,result)
    return result

def validate_index(data,expected):
    if not isinstance(data,dict) or data.get('schema')!=2 or data.get('fingerprint')!=expected:
        raise ValueError('索引版本或文档指纹不匹配')
    chunks=data.get('chunks')
    if not isinstance(chunks,list) or not chunks:
        raise ValueError('知识片段为空')
    identifiers=set()
    for c in chunks:
        if not isinstance(c,dict) or not all(isinstance(c.get(k),str) for k in ('id','file','title','text','source')):
            raise ValueError('片段字段类型错误')
        if not re.fullmatch(r'C\d+',c['id']) or c['id'] in identifiers or not c['text'].strip():
            raise ValueError('片段编号重复或正文为空')
        identifiers.add(c['id'])
    lexical=data.get('lexical')
    if not isinstance(lexical,dict) or not isinstance(lexical.get('counts'),list) or len(lexical['counts'])!=len(chunks):
        raise ValueError('词频与片段数量不匹配')
    df=Counter()
    total=0
    for count in lexical['counts']:
        if not isinstance(count,dict) or not all(isinstance(k,str) and type(v) is int and v>0 for k,v in count.items()):
            raise ValueError('词频必须为正整数')
        df.update(count.keys())
        total+=sum(count.values())
    average=lexical.get('average')
    if type(average) not in (int,float) or not math.isfinite(average) or average<=0:
        raise ValueError('平均长度无效')
    stored_df=lexical.get('df')
    if (not isinstance(stored_df,dict) or not all(type(v) is int and v>0 for v in stored_df.values())
            or dict(df)!=stored_df or not math.isclose(average,total/len(chunks),rel_tol=1e-9)):
        raise ValueError('词频统计不一致')
    return data


def load_knowledge():
    from .config import DATA_DIR
    docs=RESOURCE_DIR/'docs'
    expected=fingerprint(docs)
    for path in (RESOURCE_DIR/'index.json',DATA_DIR/'index.json'):
        try:
            return validate_index(json.loads(path.read_text('utf-8')),expected)
        except (OSError,ValueError,KeyError,TypeError):
            continue
    return build_index(docs,DATA_DIR/'index.json')
