from .topics import carry_context, detect_topics, is_comparison, is_followup

class Conversation:
    def __init__(self):
        self.messages = []

    def _anchor_and_latest(self, turns):
        selected = turns if len(turns) < 2 else [turns[0], turns[-1]]
        return [self.messages[index]['content'] for index in selected]

    def _choose_topic(self, question, active, recent_by_topic):
        if not is_followup(question):
            return []
        matches = [recent_by_topic[topic] for topic in detect_topics(question)
                   if topic in recent_by_topic]
        active_questions = self._anchor_and_latest(active)
        if carry_context(question, active_questions) and (
            not matches or detect_topics(' '.join(active_questions))
        ):
            return active
        return max(matches, key=lambda turns: turns[-1], default=[])

    def _context_turns(self, question):
        previous = [index for index, message in enumerate(self.messages) if message['role']=='user']
        if is_comparison(question):
            return previous[-2:]
        active = []
        recent_by_topic = {}
        for index in previous:
            prior = self.messages[index]['content']
            context = active if is_comparison(prior) else self._choose_topic(prior, active, recent_by_topic)
            active = [*context, index]
            for topic in detect_topics(' '.join(self._anchor_and_latest(active))):
                recent_by_topic[topic] = active
        return self._choose_topic(question, active, recent_by_topic)

    def context_questions(self, question):
        return self._anchor_and_latest(self._context_turns(question))

    def retrieval_query(self, question):
        return ' '.join(self.context_questions(question)+[question])

    def history(self, question=None):
        messages=self.messages
        if question is not None:
            # Turn indexes keep interleaved messages from other topics out of the request.
            messages = [message for index in self._context_turns(question)
                        for message in self.messages[index:index + 2]]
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
