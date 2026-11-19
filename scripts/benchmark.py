"""Repeatable local CPU measurements. Not production SLO or API latency."""
import json
from pathlib import Path
import platform
import statistics
import sys
import time
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from npp_assistant import __version__
from npp_assistant.knowledge import load_knowledge
from npp_assistant.retrieval import Retriever

def main():
    started=time.perf_counter()
    data=load_knowledge()
    retriever=Retriever(data['chunks'],data['lexical'])
    startup_ms=(time.perf_counter()-started)*1000
    questions=json.loads((ROOT/'tests/quality_cases.json').read_text('utf-8'))['retrieval']
    timings=[]
    for _ in range(5):
        for case in questions:
            started=time.perf_counter()
            retriever.search(case['question'])
            timings.append((time.perf_counter()-started)*1000)
    ordered=sorted(timings)
    report=dict(version=__version__,python=platform.python_version(),platform=platform.platform(),
                chunks=len(data['chunks']),samples=len(timings),knowledge_and_retriever_ms=round(startup_ms,3),
                retrieval_p50_ms=round(statistics.median(timings),3),retrieval_p95_ms=round(ordered[int(.95*len(ordered))-1],3),
                scope='development machine; local CPU only; no GUI startup or API latency')
    (ROOT/'reports'/f'benchmark_v{__version__}.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),'utf-8')
    print(json.dumps(report,ensure_ascii=True))

if __name__=='__main__':main()
