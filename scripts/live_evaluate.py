"""Explicitly run paid live evaluation. Never stores the API key."""
import getpass
import json
import sys
import time
from pathlib import Path
from urllib.parse import urlparse
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from npp_assistant.config import Settings
from npp_assistant.conversation import Conversation
from npp_assistant.knowledge import load_knowledge
from npp_assistant.retrieval import Retriever
from npp_assistant.qa import Assistant
from npp_assistant.llm import ModelClient
from npp_assistant.diagnostics import AppError

def main():
    print('将运行 30 道单轮及 5 组多轮测试。需要模型回答的每个问题会生成初稿并自查一次，会产生 API 费用。')
    if input('输入 RUN 开始：').strip()!='RUN':
        return
    settings=Settings.load()
    key=getpass.getpass('API Key（不保存）：')
    raw_client=ModelClient(settings,key)
    class MeteredClient:
        calls=0
        def chat(self,messages):
            self.calls+=1
            return raw_client.chat(messages)
    client=MeteredClient()
    data=load_knowledge()
    assistant=Assistant(Retriever(data['chunks'],data['lexical']))
    report=[]
    target=ROOT/'reports'/'live_results.json'
    target.parent.mkdir(exist_ok=True)
    def run(identifier,question,conversation,expected):
        start=time.perf_counter()
        before=client.calls
        try:
            result=assistant.ask(question,conversation,client)
            conversation.commit(question,result.text)
            item=dict(id=identifier,question=question,answer=result.text,sources=result.sources,expected=expected,
                      kind=result.kind,manual_verdict='待人工核对',
                      manual_scores=dict(correctness=None,source_support=None,completeness=None,clarification=None,concision=None))
        except AppError as exc:
            item=dict(id=identifier,question=question,error=str(exc),expected=expected,manual_verdict='调用失败')
        item.update(elapsed_seconds=round(time.perf_counter()-start,3),generation_calls=client.calls-before,
                    service=urlparse(settings.base_url).hostname,model=settings.model,document_fingerprint=data['fingerprint'])
        report.append(item)
        target.write_text(json.dumps(report,ensure_ascii=False,indent=2),'utf-8')
        print(identifier,'recorded')
    for case in json.loads((ROOT/'tests'/'cases.json').read_text('utf-8')):
        run(case['id'],case['question'],Conversation(),case['points'])
    for case in json.loads((ROOT/'tests'/'followups.json').read_text('utf-8')):
        conversation=Conversation()
        for i,question in enumerate(case['turns'],1):
            run(f"{case['id']}-{i}",question,conversation,case['expected'])
    print('结果已保存到 reports/live_results.json；模型正确性需人工按预期要点评分。')

if __name__=='__main__':main()
