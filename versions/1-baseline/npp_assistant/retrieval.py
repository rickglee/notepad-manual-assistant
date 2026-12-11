import math
import re
from collections import Counter

ALIASES = {
 '乱码 编码 utf8 utf-8 ansi': 'encoding encode character set utf conversion',
 '插件 安装 更新 卸载 灰色': 'plugin plugins admin install update remove',
 '快捷键 按键 冲突': 'shortcut mapper keyboard shortcuts',
 '正则 空行 空白行 替换 批量': 'regular expression regex replace searching blank line',
 '查找 搜索 文件夹': 'find search directory files',
 '分屏 对比 克隆': 'view clone move document',
 '行号': 'line number margin',
 '换行符 换行 crlf lf': 'eol conversion line ending',
 '自动换行': 'word wrap',
 '宏 录制 重复': 'macro record playback',
 '主题 深色 字体': 'style configurator theme font',
 '保存 备份 恢复 会话': 'backup session save restore',
 '缩进 制表符 空格': 'indent tab space',
 '语言 高亮': 'language syntax highlighting',
 '书签': 'bookmark mark',
}

def tokenize(text):
    text = text.lower()
    words = re.findall(r'[a-z0-9_+-]+', text)
    for run in re.findall(r'[\u4e00-\u9fff]+', text):
        words.extend(run[i:i+2] for i in range(len(run)-1))
    return words

def expand(query):
    lower = query.lower()
    extra = [value for keys, value in ALIASES.items() if any(k in lower for k in keys.split())]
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
        terms = set(tokenize(expand(query)))
        results = []
        for chunk, counts in zip(self.chunks, self.counts):
            score = 0.0
            length = sum(counts.values())
            for term in terms:
                frequency = counts[term]
                if frequency:
                    idf = math.log(1+(len(self.chunks)-self.df[term]+0.5)/(self.df[term]+0.5))
                    score += idf*frequency*2.2/(frequency+1.2*(0.25+0.75*length/self.average))
            if score > 0:
                results.append(dict(chunk=chunk, score=round(score,3)))
        return sorted(results, key=lambda x:x['score'], reverse=True)[:limit]
