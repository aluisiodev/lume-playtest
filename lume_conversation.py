"""Python port of LumeConversation.cs and LumeIntentClassifier.cs. One instance per player."""
import json
import unicodedata

import numpy as np

from lume_nlp import clean
from lume_privacy import mask

SHORT_ANSWERS = {word: answer for answer, words in {
    'Yes': 'yes|y|yeah|yep|yup|sure|of course|i do|okay|ok|please do|yes please|sim|s|ss|claro|quero|aham|uhum|pode|pode ser|com certeza|sim quero|lembro',
    'No': 'no|n|nope|nah|never|i dont|no way|no thanks|nao|nn|nem|nunca|nao quero|de jeito nenhum',
    'Why': 'why|why not|how come|what do you mean|porque|por que|pq|como assim|por que nao',
}.items() for word in words.split('|')}


def plain(text):
    out = ''
    for c in unicodedata.normalize('NFD', text.lower()):
        if unicodedata.category(c) == 'Mn' or c in "'\u2019":
            continue
        out += c if c.isalnum() else ' '
    return ' '.join(out.split())


class Brain:
    """The parts every player shares: encoder, intent layer and lines."""

    def __init__(self, folder, encoder):
        self.encoder = encoder
        intents = json.load(open(folder + '/lume_intents.json', encoding='utf8'))
        lines = json.load(open(folder + '/lume_lines.json', encoding='utf8'))
        self.intents, self.min_score = intents['intents'], intents['minScore']
        self.bias = np.array(intents['bias'])
        self.weights = np.array(intents['weights']).reshape(-1, intents['dim'])
        self.lines = lines['lines']
        self.topics = {t['intent']: t for t in lines['topics']}
        # Always compared in English, so both languages pick the same line.
        self.line_meaning = {l['id']: encoder([l['en']])[0] for l in self.lines}

    def classify(self, meaning):
        z = self.weights @ meaning + self.bias
        p = np.exp(z - z.max())
        p /= p.sum()
        order = [int(i) for i in np.argsort(-p)]
        best = order[0]
        first, second = [i for i in order if self.intents[i] != 'Unknown'][:2]
        return dict(guess=self.intents[best], score=float(p[best]), first=self.intents[first],
                    second=self.intents[second], first_score=float(p[first]))


class Conversation:
    def __init__(self, brain):
        self.brain, self.said, self.last = brain, set(), None
        self.unsure, self.told_about_care = 0, False

    def line(self, line_id):
        return next(l for l in self.brain.lines if l['id'] == line_id)

    def reply(self, message, portuguese):
        """Returns (line, text, reading). reading is None when the model was not needed."""
        text = plain(message)
        if text in SHORT_ANSWERS:
            self.unsure, answer = 0, SHORT_ANSWERS[text]
            line = next((l for l in self.brain.lines if self.last and l.get('parent') == self.last['id'] and l.get('answer') == answer), None)
            return self.say(line or next(l for l in self.brain.lines if l['intent'] == 'Loose' and l.get('answer') == answer), portuguese, None)
        if not text or not clean(message):
            return self.say(self.line('Unsure2'), portuguese, None)

        if mask(message) != message:
            self.unsure = 0
            return self.say(self.line('Private2' if self.last and self.last['id'] == 'Private1' else 'Private1'), portuguese, None)

        meaning = self.brain.encoder([message])[0]
        r = self.brain.classify(meaning)
        intent = r['guess'] if r['score'] >= self.brain.min_score else 'Unknown'
        if intent == 'Unknown':
            ask = self.unsure == 0 and r['guess'] != 'Unknown' and r['first_score'] > .2
            line = self.line('Unsure1' if ask else 'Unsure2' if self.unsure == 0 else 'Unsure3')
            self.unsure += 1
            line, out, r = self.say(line, portuguese, r)
            if ask:
                key = 'pt' if portuguese else 'en'
                out = out.replace('{a}', self.brain.topics[r['first']][key]).replace('{b}', self.brain.topics[r['second']][key])
            return line, out, r

        self.unsure = 0
        if intent == 'Greeting' and self.told_about_care:
            self.told_about_care = False
            return self.say(self.line('Remember1'), portuguese, r)
        if intent in ('Hunger', 'Sleep', 'Medicine'):
            self.told_about_care = True
        options = [l for l in self.brain.lines if l['intent'] == intent and not l.get('parent')]
        if all(l['id'] in self.said for l in options):
            self.said -= {l['id'] for l in options}
        line = max((l for l in options if l['id'] not in self.said), key=lambda l: float(meaning @ self.brain.line_meaning[l['id']]))
        self.said.add(line['id'])
        return self.say(line, portuguese, r)

    def say(self, line, portuguese, reading):
        self.last = line
        return line, line['pt' if portuguese else 'en'], reading
