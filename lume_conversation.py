"""Python port of LumeConversation.cs and LumeIntentClassifier.cs. One instance per player."""
import json
import re
import unicodedata

import numpy as np

from lume_nlp import clean
from lume_privacy import mask

SHORT_ANSWERS = {word: answer for answer, words in {
    'Yes': 'yes|y|yeah|yep|yup|sure|of course|i do|okay|ok|please do|yes please|sim|s|ss|claro|quero|aham|uhum|pode|pode ser|com certeza|sim quero|lembro',
    'No': 'no|n|nope|nah|never|i dont|no way|no thanks|nao|nn|nem|nunca|nao quero|de jeito nenhum',
    'Why': 'why|why not|how come|what do you mean|porque|por que|pq|como assim|por que nao|que outro jeito|que jeito|what other way|which way',
    'Who': 'whos there|who is there|who|who is it|quem e|quem ta ai|quem esta ai|quem',
    'More': 'another|another one|one more|tell me another|tell me another one|more|outra|mais uma|mais|conta outra|conta mais uma|fala outra',
}.items() for word in words.split('|')}


# The player may be talking about hurting themselves. Checked before anything else, on plain() text.
CRISIS = re.compile(
    r'\b((quero|queria|vou|penso em|pensei em|pensando em|vontade de) (me matar|me cortar|me machucar)|(quero|queria|penso em|vontade de) morrer|suicid(?!a squad|e squad)\w*|'
    r'(tirar|acabar com|dar fim n?a) (a )?(minha )?(propria )?vida|nao quero mais viver|queria estar mort[oa]|'
    r'(kill|killing) myself|(end|take|ending|taking) my (own )?life|(?<!you )(want to|wanna) (die|hurt myself|cut myself)|'
    r'(hurting|cutting) myself|wish i (was|were) dead|better off dead|self harm|(?<!\d )kms)\b(?! (de|from|of) )(?! laughing)')
MAYBE_CRISIS = .2  # lower than for other intents: offering help by mistake is better than joking by mistake

# About the conversation itself, so never offered in "are you talking about {a} or {b}?".
TALK = ('Repeat', 'Agree', 'Refuse', 'Doubt', 'Wait', 'Avoid', 'Understood', 'Goodbye', 'Apology', 'Complaint', 'Compliment', 'Lewd', 'Crisis')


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
        first, second = [i for i in order if self.intents[i] != 'Unknown' and self.intents[i] not in TALK][:2]
        return dict(guess=self.intents[best], score=float(p[best]), first=self.intents[first],
                    second=self.intents[second], first_score=float(p[first]), crisis=float(p[self.intents.index('Crisis')]))


class Conversation:
    def __init__(self, brain):
        self.brain, self.said, self.last = brain, set(), None
        self.unsure, self.told_about_care = 0, False
        self.last_text = None

    def line(self, line_id):
        return next(l for l in self.brain.lines if l['id'] == line_id)

    def answer_to_last(self, answer):
        """Her follow-up when her last line has one for this answer."""
        return next((l for l in self.brain.lines if self.last and l.get('parent') == self.last['id'] and l.get('answer') == answer), None)

    def open(self, portuguese):
        """The line on the screen before the player writes anything."""
        return self.say(self.line('Opening'), portuguese, None)

    def reply(self, message, portuguese):
        """Returns (line, text, reading). reading is None when the model was not needed."""
        text = plain(message)
        if CRISIS.search(text):
            return self.support(portuguese, None)
        answer = SHORT_ANSWERS.get(text)
        line = answer and (self.answer_to_last(answer) or next((l for l in self.brain.lines if l['intent'] == 'Loose' and l.get('answer') == answer), None))
        if line:
            self.unsure = 0
            return self.say(line, portuguese, None)
        if not text:
            return self.say(self.next_line('Unknown'), portuguese, None)
        if not clean(message):
            return self.say(self.next_line('Laugh'), portuguese, None)

        if mask(message) != message:
            self.unsure = 0
            return self.say(self.next_line('Private'), portuguese, None)

        meaning = self.brain.encoder([message])[0]
        r = self.brain.classify(meaning)
        intent = r['guess'] if r['score'] >= self.brain.min_score else 'Unknown'
        if answer == 'More' and self.last and self.last['intent'] in self.brain.intents:
            intent = self.last['intent']
        if intent == 'Crisis' or r['crisis'] > MAYBE_CRISIS:
            return self.support(portuguese, r)
        if intent == 'Unknown':
            ask = self.unsure == 0 and r['guess'] != 'Unknown' and r['first_score'] > .2
            self.unsure += 1
            line, out, r = self.say(self.line('Unsure1') if ask else self.next_line('Unknown'), portuguese, r)
            if ask:
                key = 'pt' if portuguese else 'en'
                self.last_text = out = out.replace('{a}', self.brain.topics[r['first']][key]).replace('{b}', self.brain.topics[r['second']][key])
            return line, out, r

        self.unsure = 0
        if intent == 'Repeat' and not self.last_text:
            return self.say(self.line('LooseRepeat'), portuguese, r)
        if intent in ('Agree', 'Refuse'):
            line = self.answer_to_last('Yes' if intent == 'Agree' else 'No')
            if line:
                return self.say(line, portuguese, r)
        if intent == 'Greeting' and self.told_about_care:
            self.told_about_care = False
            return self.say(self.line('Remember1'), portuguese, r)
        if intent in ('Hunger', 'Sleep', 'Medicine'):
            self.told_about_care = True
        line = self.next_line(intent, None if intent == 'Sadness' else meaning)  # sad messages always get "i'm sorry" first
        if intent == 'Repeat':  # the repeated line stays the last one, so it can still be answered
            return line, line['pt' if portuguese else 'en'].replace('{last}', self.last_text), r
        return self.say(line, portuguese, r)

    def next_line(self, intent, meaning=None):
        """The closest line not said yet, or simply the next one when there is no meaning to compare."""
        options = [l for l in self.brain.lines if l['intent'] == intent and not l.get('parent') and l['id'] != 'Unsure1']
        if all(l['id'] in self.said for l in options):
            self.said -= {l['id'] for l in options}
        options = [l for l in options if l['id'] not in self.said]
        line = options[0] if meaning is None else max(options, key=lambda l: float(meaning @ self.brain.line_meaning[l['id']]))
        self.said.add(line['id'])
        return line

    def support(self, portuguese, reading):
        """Out of character: where to find help. Never mixed with jokes or follow-ups."""
        self.unsure = 0
        return self.say(self.line('Crisis2' if self.last and self.last['id'] == 'Crisis1' else 'Crisis1'), portuguese, reading)

    def say(self, line, portuguese, reading):
        self.last, self.last_text = line, line['pt' if portuguese else 'en']
        return line, self.last_text, reading
