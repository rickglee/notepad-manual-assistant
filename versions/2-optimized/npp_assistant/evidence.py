"""Conservative entity checks: generic plugin instructions are not plugin facts."""
import re

# Interface vocabulary and question words are not third-party plugin identities.
GENERIC_WORDS=set('notepad++ notepad windows plugin plugins admin available installed updates install installing installation uninstall update remove default shortcut shortcuts key keys keyboard how do does i to the a an of for in on with and or is what can its this that please api dll ctrl alt shift which where why are my your use using method way steps help'.split())

def plugin_names(question):
    question=re.sub(r'https?://\S+',' ',question)
    if not re.search(r'插件|\bplugins?\b',question,re.I):
        return []
    names=[]
    group=[]
    last_end=0
    def flush():
        if group:
            names.append(' '.join(group))
            group.clear()
    for match in re.finditer(r'[A-Za-z][A-Za-z0-9_.+-]*',question):
        word=match.group().strip('.')
        if question[last_end:match.start()].strip():
            flush()
        if (word.casefold() in GENERIC_WORDS or re.match(r'^(ctrl|alt|shift)\+',word,re.I)
                or re.fullmatch(r'(?:windows|win)\d+|x(?:32|64|86)|arm64|v\d+(?:\.\d+)*',word,re.I)):
            flush()
        else:
            group.append(word)
        last_end=match.end()
    flush()
    # Quoted Chinese names and explicit "名为..." patterns are reliable enough
    # to guard. Unmarked Chinese noun phrases remain a prompt-level limitation.
    for pattern in (r'[“「『"]([^”」』"\n]{2,60})[”」』"]\s*(?:的)?插件',
                    r'(?:插件|名为|叫作|叫做)\s*[“「『"]([^”」』"\n]{2,60})[”」』"]',
                    r'(?:名为|叫作|叫做)\s*([\u4e00-\u9fff]{2,20}?)\s*(?:的)?插件'):
        names.extend(re.findall(pattern,question))
    return list(dict.fromkeys(name for name in names if 1<len(name)<=80))[:4]

def mentions(chunk,name):
    text=chunk['title']+'\n'+chunk['text']
    pattern=r'(?<![A-Za-z0-9_])'+r'\s+'.join(re.escape(part) for part in name.split())+r'(?![A-Za-z0-9_])'
    return re.search(pattern,text,re.I) is not None

def plugin_evidence(question,chunks):
    names=plugin_names(question)
    matches={name:[c for c in chunks if mentions(c,name)] for name in names}
    return matches

def unknown_plugin_answer(names):
    named='、'.join(names)
    return (f'当前本地知识库未找到「{named}」的具体插件资料。'
        '因此无法确认它是否存在、是否收录于 Plugins Admin，也不能确认安装方式或默认快捷键。\n\n'
        '请提供准确的插件名称或官方项目说明，便于进一步核对。'
        '不能仅依据通用插件安装说明，认定该插件可以在管理器中搜索并安装。'
        '“知识库未收录”不等于“插件不存在”。')
