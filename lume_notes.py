"""What the player told Lume in this conversation: pets, people, work, likes, plans. She uses it to answer "what's my cat's name?",
to understand "he is messy" and to bring things up again. It stays in memory: the site never saves it.
The expressions are in lume_notes.json, which the game reads too (LumeNotes.cs). They run on fold(): lowercase, no accents, no apostrophes."""
import json
import re
import unicodedata

from nlp.word_reader import no_accents

PREPOSITION = {'': 'de', 'o': 'do', 'a': 'da', 'os': 'dos', 'as': 'das'}  # "adoro a praia" becomes "gosta da praia"
YOURS = {'seu': 'do', 'sua': 'da', 'seus': 'dos', 'suas': 'das'}  # "amo minha avó" becomes "gosta da sua avó"
SHE, HE = {'minha', 'minhas', 'nossa', 'uma', 'a', 'da'}, {'meu', 'nosso', 'um', 'o', 'do'}
FAMILY = {'mom', 'mum', 'dad', 'grandma', 'grandpa'}  # nobody says "my" before these when talking about their own
SAYS_SHE = {'she', 'her', 'hers', 'shes', 'ela', 'dela', 'nela'}
OLD_ENOUGH = 3  # messages before she brings a note up by herself
STILL_ABOUT = 5  # messages for which "he" still means the same one
SAME_TALK = 20  # messages after which "earlier you said" is too old


def fold(text):
    """(text to search, text to quote), letter by letter the same length. Neither has capital letters."""
    quote = unicodedata.normalize('NFC', text).lower().replace('\u2019', "'").replace("'ll", ' ll').replace("'", '')
    return ''.join(no_accents(c)[:1] or ' ' for c in quote), quote


def is_name(message, who, name):
    """"my sister Ana": a capital letter after a word without one. "MY DOG DIED" and "My Dog Died" have no name."""
    words = {no_accents(w.lower()): w for w in re.findall(r'[\w-]+', unicodedata.normalize('NFC', message).replace("'", '').replace('\u2019', ''))}
    who, name = words.get(who.split()[-1], 'X'), words.get(name, 'x')
    return who.islower() and name[0].isupper() and name[1:].islower()


class NoteRules:
    """The compiled lume_notes.json. Every player shares it."""

    def __init__(self, path):
        with open(path, encoding='utf8') as f:
            data = json.load(f)
        self.facts = [dict(d, text=re.compile(d['text'])) for d in data['facts']]
        self.asks = [dict(d, text=re.compile(d['text'])) for d in data['asks']]
        self.cut, self.ends, self.nothing = set(data['cut']), set(data['ends']), set(data['nothing'])
        self.same = {s['word']: s['becomes'] for s in data['same']}  # a kitten is a cat
        self.swap = {s['word']: s['becomes'] for s in data['swap']}
        self.say = {s['kind']: s for s in data['say']}
        self.animal = re.compile(data['animals'])
        self.someone = re.compile(r'(?:\b(\w+) )?\b(' + data['animals'] + '|' + data['relatives'] + r')s?\b')
        self.my_someone = re.compile(r'\b(my|our|meus?|minhas?|nosso|nossa) (?:\w+ ){0,2}?(' + data['animals'] + '|' + data['relatives'] + r')s?\b')
        # "her dog", "my sister's dog", "o cachorro dela", "o cachorro da minha irma"
        someone = '(' + data['animals'] + '|' + data['relatives'] + ')'
        self.their_someone = re.compile(rf'\b(?:his|her|their|my {someone}s) {someone}\b|\b([oa]) {someone} d(?:el[ea]s?|[oa] (?:meu|minha) {someone})\b')
        self.and_you, self.and_them, self.your_favorite, self.pointers, self.pronouns, self.many_pointers, self.just_name, self.in_portuguese, self.leaving, self.sick, self.well, self.proud, self.unkind, self.women, self.men = (
            re.compile(data[k]) for k in ('andYou', 'andThem', 'yourFavorite', 'pointers', 'pronouns', 'manyPointers', 'justName', 'inPortuguese', 'leaving', 'sick', 'well', 'proud', 'unkind', 'women', 'men'))

    def tidy(self, search, quote):
        """The thing itself: "jogar bola porque" is "jogar bola". None when nothing useful is left."""
        words = list(zip(search.split(), quote.split()))
        words = words[:next((i for i, (w, _) in enumerate(words) if w in self.cut), 4)][:4]
        while words and words[-1][0] in self.ends:
            words.pop()
        if not words or words[0][0] in self.nothing or all(len(w) < 2 for w, _ in words):
            return None
        return ' '.join(self.swap.get(w, q) for w, q in words)


class Notes:
    """One player."""

    def __init__(self, rules):
        self.rules = rules
        self.facts = []   # dict(kind, who, word, she, theirs, value, pt, turn, used, many), the oldest first
        self.topics = []  # (turn, topic) of the last messages
        self.said = []    # (turn, message, who it is about or None) of the last messages
        self.turn = 0
        # Pets and people of the last messages, the one the conversation is about at the end: dict(who, word, she, animal, many, theirs, sick, well, turn).
        # who is "gato", without accents and the same for a kitten and a cat. word is what the player typed. theirs: "her dog"
        self.people = []
        self.pointer = None  # the "he" in this message, when she knows who that is
        self.gone = set()  # the ones who died, never brought up by her
        self.sad_until = 0  # up to this message, no jokes when she does not understand

    def find(self, kind, who=None):
        """The newest fact of this kind. The player's own dog comes before somebody else's."""
        facts = [f for f in reversed(self.facts) if f['kind'] == kind and who in (None, f['who'])]
        return next((f for f in facts if not f['theirs']), facts[0] if facts else None)

    def known(self, who):
        """The newest one the conversation calls this, or None."""
        return next((p for p in reversed(self.people) if p['who'] == who), None)

    def personal(self):
        """Names of pets and people, and where the player lives ("em Osasco" without the "em")."""
        return [f['value'] if f['kind'] == 'named' else f['value'].split(' ', 1)[1] for f in self.facts if f['kind'] in ('named', 'home')]

    def someone(self):
        """The one the conversation is about now, or None."""
        return self.people[-1] if self.people and self.turn - self.people[-1]['turn'] <= STILL_ABOUT else None

    def someone_now(self):
        """The one this message is about, or None."""
        return self.people[-1] if self.people and self.people[-1]['turn'] == self.turn else None

    def meet(self, one):
        """The conversation is about this one now."""
        self.people = [p for p in self.people if (p['who'], p['theirs']) != (one['who'], one['theirs'])][-3:] + [one]

    def mourn(self):
        """Somebody died: she never brings them up again."""
        if self.someone_now():
            self.gone.add(self.someone_now()['who'])

    def write(self, message, topic):
        """After her answer."""
        about = self.someone_now()
        self.said = (self.said + [(self.turn, message, about and about['who'])])[-30:]
        self.topics = (self.topics + [(self.turn, topic)])[-60:]
        if topic in ('Goodbye', 'Sleep') and self.rules.leaving.search(fold(message)[0]):
            self.topics.append((self.turn, 'Left'))

    def hear(self, message):
        """Reads one message before she answers it. Returns the new fact in it, or None."""
        search, quote = fold(message.strip())
        theirs, rest = self.rules.their_someone.search(search), search
        owner = theirs and (theirs[1] or theirs[5])
        if theirs and (owner or self.someone()):  # "her dog" is a new one, not her
            rest = search[:theirs.start()] + ' ' * len(theirs[0]) + search[theirs.end():]
            if owner:
                self.meet(dict(self.person(owner), word=quote[slice(*theirs.span(1 if theirs[1] else 5))], she='minha ' in theirs[0]))
            group = 2 if theirs[2] else 4
            self.meet(dict(self.person(theirs[group], True), word=quote[slice(*theirs.span(group))], she=theirs[3] == 'a'))
        self.pointer = None
        found = list(self.rules.my_someone.finditer(rest))
        if not found:  # "the cat" counts when she knows about a cat
            m = self.rules.someone.search(rest)
            found = [m] if m and (m[2] in FAMILY or self.knows(self.same(m[2]))) else []
        for m in reversed(found):  # "my mom yelled at my dad" is about mom, but "he" is dad
            before, known = m[1] or '', self.known(self.same(m[2]))
            one = self.person(m[2], m.re is self.rules.someone and known is not None and known['theirs'])
            one['word'] = quote[slice(*m.span(2))]
            one['many'] = m.end() > m.end(2) and not re.search(r"['\u2019]s\b", message)
            if m[2][-1] not in 'ao' or m[2] in ('avo', 'vo'):
                one['she'] = before in SHE or before not in HE and one['she']
            self.meet(one)
        if not found:
            named = next((f for f in self.facts if f['kind'] == 'named' and re.search(rf"\b{re.escape(fold(f['value'])[0])}\b", rest)), None)
            if named:
                self.meet(dict(self.person(named['who'], named['theirs']), word=named['word'], she=named['she']))
            else:
                self.pointer = self.points(rest)
        one = self.someone_now()
        if one:
            one['well'] = bool(one['sick'] and self.rules.well.search(search))
            one['sick'] = not one['well'] and bool(one['sick'] or self.rules.sick.search(search))
        new = None
        for part in re.finditer(r'[^.!?;\n]+[.!?;\n]*', search):
            if '?' in part[0]:  # questions tell nothing about the player
                continue
            for d in self.rules.facts:
                m = d['text'].search(part[0])
                if not m or d['capital'] and not is_name(message, m[d['who']], m[d['value']]):
                    continue
                fact = self.fact(d, m, quote[part.start():part.end()])
                if fact and d['quiet']:
                    self.keep(fact)
                elif fact and (new is None or new['kind'] not in ('named', 'favorite')):
                    new = self.keep(fact)
        return new

    def same(self, word):
        return self.rules.same.get(word, word)

    def owners(self, fact):
        """The pets and people of this fact: "two dogs and a kitten" is about "dog" and "cat"."""
        return {self.same(m[2]) for m in self.rules.someone.finditer(fold(fact['value'])[0])} if fact['kind'] == 'pet' else {fact['who']}

    def knows(self, who):
        return self.known(who) or any(who in self.owners(f) for f in self.facts if f['kind'] in ('pet', 'named'))

    def points(self, search):
        """Finds the "he" of the message and makes him the one the conversation is about."""
        for m in self.rules.pronouns.finditer(search):
            for one in reversed(self.people):
                if self.turn - one['turn'] <= STILL_ABOUT and self.agrees(one, m[0]):
                    one['turn'] = self.turn
                    self.meet(one)
                    return m
        return None

    def agrees(self, one, pronoun):
        """"ela" can be your sister, but not your dad."""
        many = bool(self.rules.many_pointers.fullmatch(pronoun))
        if many or one['many']:
            return many and one['many']
        if self.rules.in_portuguese.fullmatch(one['who']):
            return one['she'] == (pronoun in SAYS_SHE)
        return not (self.rules.men if pronoun in SAYS_SHE else self.rules.women).fullmatch(one['who'])

    def person(self, word, theirs=False):
        who = self.same(word)
        before = next((p for p in self.people if (p['who'], p['theirs']) == (who, theirs)), None)
        return dict(who=who, word=word, she=word[-1] == 'a' or word in ('mae', 'mulher'), animal=bool(self.rules.animal.fullmatch(word)), many=False, theirs=theirs,
                    sick=bool(before and before['sick']), well=False, turn=self.turn)

    def just_a_name(self, message):
        """Her question was "what's the name?" and this is all the player wrote."""
        search, quote = fold(message.strip())
        m = self.rules.just_name.fullmatch(search)
        if not m or not self.someone() or m[1] in self.rules.nothing | self.rules.ends | self.rules.cut:
            return None
        return self.name_it(quote[slice(*m.span(1))], self.someone())

    def name_it(self, name, one):
        return dict(kind='named', who=one['who'], word=one['word'], she=one['she'], theirs=one['theirs'], value=name[:1].upper() + name[1:], many=False, pt=True, turn=self.turn, used=False)

    def fact(self, d, m, quote):
        group = d['value'] if m[d['value']] else 2
        kind, value = d['kind'], quote[slice(*m.span(group))]
        who = word = m[d['who']] if d['who'] else ''
        she = False
        if kind == 'named':
            one = self.someone()
            if d['who']:
                one = self.known(self.same(who))
                if not one:
                    one = self.person(who)
                    self.meet(one)
                one['many'] = False  # "my dogs name is Rex"
            if not one or m[d['value']] in self.rules.nothing | self.rules.ends | self.rules.cut:
                return None
            return self.name_it(value, one)
        if kind != 'pet':  # "two dogs and a cat" stays whole
            value = self.rules.tidy(m[group], value)
        if not value:
            return None
        if kind == 'favorite':
            word, she = quote[slice(*m.span(d['who']))], m[0].startswith('minha')
        if d['before']:
            before = m[d['before']] or ''
            if kind in ('like', 'hate'):
                before = YOURS.get(value.split()[0], 'de') if before == '' else PREPOSITION.get(before, before)
            value = before + ' ' + value
        if kind == 'pet':
            one = dict(self.person(self.rules.someone.search(m[group])[2]), many=d['many'])
            one['she'] = d['start'] == 'uma ' or one['she']
            self.meet(one)
        return dict(kind=kind, who=who, word=word, she=she, theirs=False, value=d['start'] + value + d['end'], many=d['many'], pt=d['pt'], turn=self.turn, used=kind == 'age')

    def keep(self, fact):
        kind = fact['kind']

        def replaced(f):
            if f['kind'] == kind:
                return f['value'] == fact['value'] or kind in ('named', 'favorite') and (f['who'], f['theirs']) == (fact['who'], fact['theirs']) or kind in ('job', 'study', 'home', 'age')
            return {f['kind'], kind} == {'like', 'hate'} and f['value'] == fact['value']
        self.facts = [f for f in self.facts if not replaced(f)][-40:] + [fact]
        return fact

    def asked(self, message):
        """(kind, who) when the message is a question about the notes, or None."""
        search = ' '.join(re.sub(r'[^\w\s-]', ' ', fold(message)[0]).split())
        for d in self.rules.asks:
            m = d['text'].search(search)
            if m:
                if d['who'] < 0:
                    return d['kind'], self.someone()['who'] if self.someone() else '?'
                return d['kind'], self.same(next((g for g in m.groups() if g), '')) if d['who'] else ''
        return None

    def last_topic(self, topics, within):
        """The newest topic of the last messages that is one of these."""
        return next((t for n, t in reversed(self.topics) if self.turn - n <= within and t in topics), None)

    def had(self, topics, before):
        """The player talked about one of these at least so many messages ago, but in this same talk."""
        return any(t in topics and before <= self.turn - n <= SAME_TALK for n, t in self.topics)

    def to_bring_up(self, portuguese, kind=None):
        """An older fact that did not come up yet."""
        return next((f for f in self.facts if not f['used'] and self.turn - f['turn'] >= OLD_ENOUGH and kind in (None, f['kind'])
                     and self.speakable(f, portuguese) and not self.owners(f) & self.gone), None)

    def speakable(self, fact, portuguese):
        """A name is the same in any language. The rest is only said in the language the player wrote it in."""
        return fact['kind'] == 'named' or fact['pt'] == portuguese

    def message_about(self, who):
        """The newest message that mentions this pet or person."""
        return next((text for _, text, about in reversed(self.said) if about == who and '?' not in text), None)

    def who(self, fact, portuguese):
        """"your cat", "o seu gato", "the dog" when it is not theirs, "your favorite food"."""
        favorite = fact.get('kind') == 'favorite'
        if fact.get('theirs'):
            return (('a ' if fact['she'] else 'o ') if portuguese else 'the ') + fact['word']
        if portuguese:
            return ('a sua ' if fact['she'] else 'o seu ') + fact['word'] + ((' favorita' if fact['she'] else ' favorito') if favorite else '')
        return 'your ' + ('favorite ' if favorite else '') + fact['word']

    def it(self, someone, portuguese):
        """The name when she knows it: "Luna", "o Tom". Else "your cat", or None when "cat" is in the other language."""
        named = next((f for f in self.facts if (f['kind'], f['who'], f['theirs']) == ('named', someone['who'], someone['theirs'])), None)
        if not named:
            return self.who(someone, portuguese) if someone['who'] == 'hamster' or bool(self.rules.in_portuguese.fullmatch(someone['who'])) == portuguese else None
        return (('a ' if someone['she'] else 'o ') if portuguese else '') + named['value']

    def tell(self, fact, portuguese):
        """The fact as a sentence: "you like pizza"."""
        return self.rules.say[fact['kind']]['pt' if portuguese else 'en'].replace('{who}', self.who(fact, portuguese)).replace('{x}', fact['value'])
