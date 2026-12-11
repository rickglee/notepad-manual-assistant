import math
import re
from collections import Counter

ALIASES = {
 '乱码 编码 utf8 utf-8 ansi 奇怪符号': 'encoding encode character set utf conversion 编码乱码',
 '插件 安装 更新 卸载 灰色 扩展功能 管理窗口': 'plugin plugins admin install update remove 插件',
 '快捷键 按键 冲突 组合键 绑定': 'shortcut mapper keyboard shortcuts 快捷键',
 '正则 空行 空白行 替换 批量 空的行': 'regular expression regex replace searching blank line 空白行',
 '查找 搜索 文件夹 目录': 'find search directory files 跨文件搜索',
 '分屏 克隆 左右各看': 'view clone move document 分屏查看 克隆文档',
 '行号 数字列': 'line number margin 行号显示',
 '换行符 行尾 行结束 crlf lf': 'eol conversion line ending 换行符',
 '自动换行 折行 随窗口 右边看不全 word-wrap': 'word wrap 自动换行',
 '不能点 不可点击 点不了 灰掉 按钮不可用': 'disabled button checkbox 灰色 不可用 复选框',
 '宏 录制 重放 编辑动作': 'macro record playback 录制宏',
 '主题 深色 字体': 'style configurator theme font',
 '保存 备份 恢复 会话 副本 另存 写入磁盘': 'backup session save restore 保存 另存为',
 '缩进 制表符 空格': 'indent tab space',
 '语言 高亮 彩色 语法显示': 'language syntax highlighting 语法高亮',
 '书签': 'bookmark mark',
}

def tokenize(text):
    text = text.lower()
    words = re.findall(r'[a-z0-9_+-]+', text)
    for run in re.findall(r'[\u4e00-\u9fff]+', text):
        words.extend(run[i:i+2] for i in range(len(run)-1))
    return words

def expand(query):
    lower = query.lower().replace('word wrap','word-wrap')
    def matches(key):
        if key.isascii():
            return re.search(r'(?<![a-z0-9_])'+re.escape(key)+r'(?![a-z0-9_])',lower) is not None
        return key in lower
    extra = [value for keys, value in ALIASES.items() if any(matches(k) for k in keys.split())]
    return query + ' ' + ' '.join(extra)

class Retriever:
    def __init__(self, chunks, lexical=None):
        self.chunks = chunks
        if lexical is not None:
            self.counts=[Counter(c) for c in lexical['counts']]
            self.df=Counter(lexical['df'])
            self.average=lexical['average']
            if len(self.counts)!=len(chunks) or self.average<=0:
                raise ValueError('文本索引统计无效')
            return
        self.counts = [Counter(tokenize(c['title']+' '+c['title']+' '+c['text'])) for c in chunks]
        self.df = Counter(term for count in self.counts for term in count)
        self.average = sum(sum(c.values()) for c in self.counts) / max(1,len(chunks))

    def serialize(self):
        return dict(counts=[dict(c) for c in self.counts],df=dict(self.df),average=self.average)

    def search(self, query, limit=5):
        original=set(tokenize(query))
        added=set(tokenize(expand(query)))-original
        # Aliases improve recall but must not drown out the user's own words.
        terms={term:1.0 for term in original}
        terms.update({term:0.35 for term in added})
        results = []
        for chunk, counts in zip(self.chunks, self.counts):
            score = 0.0
            length = sum(counts.values())
            for term,weight in terms.items():
                frequency = counts[term]
                if frequency:
                    idf = math.log(1+(len(self.chunks)-self.df[term]+0.5)/(self.df[term]+0.5))
                    score += weight*idf*frequency*2.2/(frequency+1.2*(0.25+0.75*length/self.average))
            if score > 0:
                results.append(dict(chunk=chunk, score=round(score,3)))
        return sorted(results, key=lambda x:x['score'], reverse=True)[:limit]
