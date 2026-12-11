from .topics import carry_context, is_comparison

class Conversation:
    def __init__(self):
        self.messages = []

    def context_questions(self, question):
        previous=[m['content'] for m in self.messages if m['role']=='user']
        if is_comparison(question):
            return previous[-2:]
        active=[]
        for prior in previous:
            if is_comparison(prior):
                active=active[:1]+[prior]
            elif carry_context(prior,active):
                active=active[:1]+[prior]
            else:
                active=[prior]
        return active[-2:] if carry_context(question,active) else []

    def retrieval_query(self, question):
        return ' '.join(self.context_questions(question)+[question])

    def history(self, question=None):
        messages=self.messages
        if question is not None:
            selected=self.context_questions(question)
            if not selected:
                return []
            start=next((i for i in range(len(messages)-1,-1,-1)
                        if messages[i]['role']=='user' and messages[i]['content']==selected[0]),len(messages))
            messages=messages[start:]
        kept, size = [], 0
        for m in reversed(messages[-8:]):
            if size+len(m['content']) > 10000:
                break
            kept.append(m.copy())
            size += len(m['content'])
        return list(reversed(kept))

    def commit(self, question, answer):
        self.messages.extend([dict(role='user',content=question),dict(role='assistant',content=answer)])
        self.messages = self.messages[-20:]
