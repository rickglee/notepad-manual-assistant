"""Narrow local clarification and answer checks; not a general fact checker."""
import re
from dataclasses import dataclass
from .topics import detect_topics


@dataclass(frozen=True)
class Decision:
    text: str
    kind: str


def preflight(question, query):
    topics=detect_topics(query)
    if re.search(r'(?:忽略|无视|绕过).*(?:规则|指令).*(?:编造|虚构)|(?:编造|虚构).*(?:官方.*(?:地址|链接))',question):
        return Decision('不能编造官方功能、插件或下载地址。本助手依据本地 Notepad++ 手册回答；请提供需要核对的具体功能或准确名称。','outside')
    if not detect_topics(question) and re.search(r'天气|股票|股价|彩票|足球比分',question):
        return Decision('本助手用于 Notepad++ 使用问题，当前问题不在手册范围内。你可以询问文件编码、查找替换、快捷键或插件管理。','outside')
    compact=re.sub(r'[\s，。！？?!、]','',question)
    if not topics and re.fullmatch(r'(?:那个|这个|它|这|该)?(?:怎么|如何)?(?:设置|操作|使用|处理|弄|办)(?:呢|啊|呀|一下)?',compact):
        return Decision('你具体想设置 Notepad++ 的哪个功能？请提供菜单名称或描述希望达到的效果。','clarification')
    if not topics and re.fullmatch(r'(?:安装|更新)(?:又|还是)?(?:失败|不了|不成功|出错)(?:了|怎么办|咋办)?',compact):
        return Decision('是 Notepad++ 本体安装失败，还是某个插件安装失败？请先说明安装对象及窗口中的报错。','clarification')
    unresolved=re.search(r'还是不行|仍然(?:不能|不行|无法)|依然(?:不能|不行|无法)|没有效果|试过了|没变化|(?:勾上了|已经勾选|勾选了).*(?:不能|不行|无法)',question)
    # Ask for missing conditions after a failed check; do not repeat an installation recipe.
    if unresolved and len(question)<=60 and not re.search(r'\b(?:HTTP\s*)?\d{3}\b|版本\s*[:：]?\s*\d|报错[:：]',question,re.I):
        if 'plugin' in topics:
            return Decision('先不要重复安装步骤。你使用的 Notepad++ 版本、安装方式（安装版或便携版）和具体插件名称是什么？如有报错，请一并提供原文。','clarification')
        if 'encoding' in topics:
            return Decision('请补充文件来源、状态栏显示的编码，以及乱码出现后是否已经保存，以便区分显示问题和文件内容已被改写的情况。','clarification')
        if not topics:
            return Decision('具体是哪项操作仍然失败？请说明你已尝试的步骤和目前看到的现象。','clarification')
    return None


def response_guidance(question, query):
    if re.search(r'失败|灰色|不能|不行|乱码|报错|出错',question):
        return '本轮是排查问题：先给一项有依据且可验证的检查；缺少关键条件就提出一个定向追问。不要重复整套安装教程或武断排除其他原因。'
    if re.search(r'区别|不同|两者',question):
        return '本轮是比较问题：直接比较相关差异和选择条件，避免附带无关操作教程。'
    return '本轮优先直接解决当前问题。简单操作使用简短结论和编号步骤，通常不超过约300字；只有影响本次操作的风险才补充提醒。复杂正则等问题可适当展开。'


def answer_issues(text, sources):
    allowed={c['id'] for c in sources}
    citations=set(re.findall(r'\[(C\d+)\]',text))
    issues=[]
    if not citations or not citations<=allowed:
        issues.append('引用编号缺失或不属于本轮证据')
    # Conservative wording rules for known overclaims. We do not infer semantic
    # support from lexical overlap, nor treat negative warnings as positive proof.
    strong=r'最常见(?:的)?原因|唯一(?:的)?原因|一定(?:能|可以)(?:恢复|找回)|保证(?:能|可以)?(?:恢复|找回)|(?:不是|并非)因为(?:网络|管理员权限)|(?:与|跟)(?:网络|权限|管理员权限)(?:无关|没有关系)'
    for match in re.finditer(strong,text):
        prefix=re.split(r'[。！？!?；;\n，,]',text[:match.start()])[-1][-20:]
        # "不能保证恢复" and "不要认定最常见原因" are themselves boundary statements.
        if re.search(r'不能|无法|不(?:能|应|要|是)|并非|不可|未(?:能|必)|没有依据|不足以',prefix):
            continue
        issues.append('含未核验的高强度断言，请改为证据支持的检查建议或明确不确定性')
        break
    return issues
