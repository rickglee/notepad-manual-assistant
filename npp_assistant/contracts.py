"""Application contracts without Qt, HTTP or filesystem dependencies."""
from dataclasses import dataclass
import math
from typing import Protocol, TypedDict

class Chunk(TypedDict):
    id: str
    file: str
    title: str
    text: str
    source: str

class SearchHit(TypedDict):
    chunk: Chunk
    score: float

class SearchPort(Protocol):
    chunks: list[Chunk]
    def search(self, query: str, limit: int = 5) -> list[SearchHit]: ...

class ModelPort(Protocol):
    def chat(self, messages: list[dict[str,str]]) -> str: ...

@dataclass(frozen=True)
class QueryPolicy:
    max_question_chars: int = 3000
    evidence_chars: int = 18000
    top_k: int = 5
    minimum_score: float = 2.5

    def __post_init__(self):
        if any(type(v) is not int or v<=0 for v in (self.max_question_chars,self.evidence_chars,self.top_k)):
            raise ValueError('查询预算必须为正整数')
        if type(self.minimum_score) not in (int,float) or not math.isfinite(self.minimum_score) or self.minimum_score<0:
            raise ValueError('检索阈值必须为非负有限数')

@dataclass(frozen=True)
class Answer:
    text: str
    sources: list[Chunk]
    kind: str = 'answer'
    request_id: str = ''
    elapsed_ms: int = 0
    generation_calls: int = 0
