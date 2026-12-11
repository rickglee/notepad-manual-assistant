"""Deterministic retrieval evaluation, never claims model accuracy without a live API."""
import json
import sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from npp_assistant.knowledge import load_knowledge
from npp_assistant.retrieval import Retriever

def main():
    data=load_knowledge()
    retriever=Retriever(data['chunks'],data['lexical'])
    cases=json.loads((ROOT/'tests'/'cases.json').read_text('utf-8'))
    report=[]
    success=0
    for c in cases:
        hits=retriever.search(c['question'])
        passed=any(c.get('expected','__none__') in h['chunk']['title'] for h in hits) if c['kind']=='supported' else None
        success+=passed is True
        report.append(dict(**c,retrieval_pass=passed,top5=[dict(id=h['chunk']['id'],title=h['chunk']['title'],score=h['score']) for h in hits],model_result='未测试：需要本地配置真实 API Key'))
    target=ROOT/'reports'
    target.mkdir(exist_ok=True)
    (target/'retrieval_results.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),'utf-8')
    print(f'Retrieval recall@5: {success}/20. Live API evaluation: pending.')

if __name__=='__main__':main()
