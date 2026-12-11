import re

class Conversation:
    def __init__(self):
        self.messages = []

    def retrieval_query(self, question):
        # Carry context only for explicit follow-up cues; complete questions switch topics.
        followup = re.search(r'^(那|那么|这个|这两|这几|两者|它|刚才|为什么|还是|如果|只|含|最后一行)|失败|灰色', question)
        if followup and self.messages:
            previous = [m['content'] for m in self.messages[-6:] if m['role']=='user']
            return ' '.join(previous[-2:]+[question])
        return question

    def history(self):
        kept, size = [], 0
        for m in reversed(self.messages[-8:]):
            if size+len(m['content']) > 10000:
                break
            kept.append(m.copy())
            size += len(m['content'])
        return list(reversed(kept))

    def commit(self, question, answer):
        self.messages.extend([dict(role='user',content=question),dict(role='assistant',content=answer)])
        self.messages = self.messages[-20:]
