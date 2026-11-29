"""Offline development diagnostics; a fake model only detects unintended API calls."""
import argparse
import hashlib
import json
import sys
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from npp_assistant.knowledge import load_knowledge
from npp_assistant.retrieval import Retriever
from npp_assistant.conversation import Conversation
from npp_assistant.qa import Assistant
import npp_assistant


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output',default='reports/quality_current.json')
    args=parser.parse_args()
    path=ROOT/'tests'/'quality_cases.json'
    cases=json.loads(path.read_text('utf-8'))
    data=load_knowledge()
    retriever=Retriever(data['chunks'],data['lexical'])
    report=dict(description=cases['description'],version=getattr(npp_assistant,'__version__','0.5 archive baseline'),suite_sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
                document_fingerprint=data['fingerprint'],live_api_called=False,retrieval=[],context=[],routing=[])
    for case in cases['retrieval']:
        hits=retriever.search(case['question'])
        rank=next((i for i,h in enumerate(hits,1) if any(t in h['chunk']['title'] for t in case['expected'])),None)
        report['retrieval'].append(dict(**case,rank=rank,top5=[dict(id=h['chunk']['id'],title=h['chunk']['title'],score=h['score']) for h in hits]))
    for case in cases['context']:
        conversation=Conversation()
        for q in case['turns']:conversation.commit(q,'历史占位，不作为事实依据。')
        query=conversation.retrieval_query(case['question'])
        passed=all(t in query for t in case['include']) and all(t not in query for t in case['exclude'])
        report['context'].append(dict(**case,query=query,passed=passed))
    class Fake:
        def __init__(self):self.calls=0
        def chat(self,messages):
            self.calls+=1
            import re
            evidence_message=next(m for m in messages if '【本轮参考文档' in m['content'])
            found=re.search(r'\[(C\d+)\]',evidence_message['content'])
            return '模拟模型占位回答，不是实际质量结果。'+(f'[{found.group(1)}]' if found else '')
    assistant=Assistant(retriever)
    for case in cases['routing']:
        conversation=Conversation()
        for q in case.get('turns',[]):conversation.commit(q,'历史占位，不作为事实依据。')
        fake=Fake()
        try:
            answer=assistant.ask(case['question'],conversation,fake)
            kind=getattr(answer,'kind','answer')
            # Old releases have no kind field. Compare observable behaviour, not new metadata.
            passed=fake.calls==0 and case['contains'] in answer.text
            item=dict(**case,actual_kind=kind,api_calls=fake.calls,answer=answer.text,passed=passed)
        except Exception as exc:
            item=dict(**case,api_calls=fake.calls,error=type(exc).__name__,passed=False)
        report['routing'].append(item)
    n=len(report['retrieval'])
    report['metrics']={f'hit_at_{k}':sum(r['rank'] is not None and r['rank']<=k for r in report['retrieval'])/n for k in (1,3,5)}
    report['metrics'].update(mrr_at_5=sum(1/r['rank'] if r['rank'] else 0 for r in report['retrieval'])/n,
        retrieval_cases=n,context_pass=sum(r['passed'] for r in report['context']),context_cases=len(report['context']),
        routing_pass=sum(r['passed'] for r in report['routing']),routing_cases=len(report['routing']))
    target=Path(args.output)
    if not target.is_absolute():target=ROOT/target
    target.parent.mkdir(parents=True,exist_ok=True)
    target.write_text(json.dumps(report,ensure_ascii=False,indent=2),'utf-8')
    print(json.dumps(report['metrics'],ensure_ascii=False,indent=2))

if __name__=='__main__':main()
