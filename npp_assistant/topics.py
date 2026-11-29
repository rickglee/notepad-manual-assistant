"""Small, inspectable topic hints. These are routing rules, not semantic classifiers."""
import re

PATTERNS = {
    'plugin':r'插件|扩展功能|\bplugins?\b|\binstall\b|管理窗口|复选框|(?:安装|卸载)按钮',
    'encoding':r'乱码|编码|奇怪符号|\butf[- ]?8\b|\bbom\b|\bansi\b|\bencoding\b',
    'eol':r'换行符|行尾|行结束|\bcrlf\b|\blf\b|\beol\b',
    'wrap':r'自动换行|折行|随窗口|右边看不全|\bword wrap\b',
    'search':r'搜索|查找|替换|正则|空行|空白行|捕获|分组|\bregex\b|normal|extended',
    'shortcut':r'快捷键|组合键|按键|绑定|\bshortcut\b',
    'view':r'分屏|克隆|左右各看|\bclone\b',
    'indent':r'缩进|制表符|\btab\b',
    'macro':r'录制|重放|重复.*动作|编辑动作|\bmacro\b|宏',
    'file':r'新建|另存|副本|文件名|保存文件|写入磁盘',
    'language':r'高亮|语法显示|彩色|\bsyntax\b',
    'line_number':r'行号|数字列',
    'style':r'主题|字体|深色|\btheme\b',
    'backup':r'备份|恢复|会话|覆盖',
}


def detect_topics(text):
    # ASCII word boundaries also work beside Chinese text, e.g. "转成UTF-8".
    return {name for name,pattern in PATTERNS.items() if re.search(pattern,text,re.I|re.ASCII)}


def is_followup(text):
    return bool(re.search(r'^(那|那么|这个|这两|这几|两者|它|刚才|回到|回过头|之前提到|前面提到|为什么|还是|仍然|依然|如果|只|含|最后一行|勾上|勾选了|已经勾选|试过|没用|不行|还有|需要提供)|失败|灰色|按钮(?:变)?灰了|不能点|没变化',text))


def is_comparison(text):
    return bool(re.search(r'这两|两者|它们.*(?:区别|不同)|前后.*区别',text))


def carry_context(question, previous):
    if not previous or not is_followup(question):
        return False
    current=detect_topics(question)
    earlier=detect_topics(' '.join(previous))
    # "它的快捷键" still refers to a named plugin, rather than switching to general shortcuts.
    if current=={'shortcut'} and 'plugin' in earlier and re.search(r'它|这个插件|该插件',question):
        return True
    # An explicitly named new topic wins even when the sentence starts with "那".
    if current and earlier and current.isdisjoint(earlier):
        return False
    return True
