"""Erases names of people, towns, schools and companies before a message is saved. It misses some: see README.md."""
import os
import re
import unicodedata

from lume_privacy import mask

HERE = os.path.dirname(os.path.abspath(__file__))


def plain(word):
    return ''.join(c for c in unicodedata.normalize('NFD', word.lower()) if not unicodedata.combining(c))


with open(HERE + '/names.txt', encoding='utf8') as f:
    NAMES = {plain(w) for line in f if line[0] != '#' for w in line.split()}
# "I'm Brazilian" and "sou do Brasil" have no name
PLACES = set('brazilian american canadian british english irish scottish australian indian mexican german french italian spanish portuguese polish '
             'russian chinese japanese korean african european christian muslim jewish catholic buddhist brasil brazil portugal'.split())
with open(HERE + '/nlp/phrases/topics.tsv', encoding='utf8') as f:
    WORDS = {w for w in re.findall(r"[\w'’]+", f.read()) if w.islower() and plain(w) not in NAMES} | PLACES | {'lume', 'kevin'}  # Kevin is her ball of dust

CAPITAL = r"[A-ZÀ-Ý][\w'’]*[a-zà-ÿ]"  # not in capitals from end to end, which is only shouting
MORE = rf"(?:\s+(?:d[aeo]s?\s+)?{CAPITAL})*"
RUN = re.compile(rf"\b{CAPITAL}{MORE}")
HANDLE = re.compile(r"(?<![\w@])@\w[\w.]{2,}")  # @someone
# "my name is Kate", "I'm from Springfield"
INTRODUCED = re.compile(rf"\b((?i:my name is|call me|i['’]?m|i am|meu nome é|me chamo|me chama de|sou [oa]|aqui é [oa]|sou d[aeo]|moro em|(?:i['’]?m|i am) from|i live in)\s+)({CAPITAL}){MORE}")
# "meu chefe se chama joão da silva", also without capitals
CALLED = re.compile(r"\b((?:se chama|(?:is|are) (?:called|named)|name is|name['’]s|nome é|nome del[ea] é|chamad[oa])\s+)([^\W\d_][\w'’-]*)", re.I)
THING = r"(?:banda|m[uú]sica|jogo|s[eé]rie|filme|anime|livro|[aá]lbum|desenho|canal|band|song|games?|show|movie|series|book|album|cartoon|channel)"
IS_A_THING = re.compile(rf"\b{THING}\b[^.!?]*$", re.I)
# "I watch Bojack Horseman", "jogo Hades e Sekiro". After "gosto de Radiohead" it can still be a person, so there a common name goes.
MANY = rf"(?:{CAPITAL}{MORE}\s*(?:,|\be\b|\band\b|\bou\b|\bor\b)\s*)*$"
VERY = r"(?: muito| mais| demais| bastante| pra caramba)?"
MEDIA = re.compile(rf"(?i:\b(?:(?:jog(?:o|a|ando|uei|ava|ar)|assist\w+|zer(?:ei|ar|ando)){VERY}(?: a?[oa]s?)?|(?:ou(?:ço|vindo|vir|vi)|escut\w+){VERY}"
                   rf"|play(?:ed|ing)?|watch(?:ed|ing)?|listen(?:ed|ing)?(?: a lot)? to|{THING}(?: favorit[oa]| preferid[oa])?(?: (?:called|named|chamad[oa]|d[ao]|is|é))?)\s+){MANY}")
TASTE = re.compile(rf"(?i:\b(?:gost\w+{VERY} de|curt(?:o|i|e|ia|indo|ir|imos){VERY}|fan of|fã d[eao])\s+){MANY}")
IN_MEDIA = re.compile(MEDIA.pattern[:-1] + rf"(?:{CAPITAL}\s+)*$")  # also in the middle of a title
WORD = re.compile(r"[^\W\d_]+")
SAINT = re.compile(r"\b(?:ave|vixe|vixi|aff|virgem|jesus|santa|santo|são|sao|san|saint)[\s,]+(?:maria[\s,]+)?$", re.I)  # "ave maria", "são paulo"
LAUGH = re.compile(r"k{2,}|(?:ha|he|hua|rs|ah|eh)+[hs]?|l+o+l+|lmf?ao", re.I)
FIRST_PART = re.compile(rf"\b({CAPITAL})(?:\s+d[aeo]s?)?\s+\[private\]")  # "Yasmina Souza", when only Souza is a common name
START = re.compile(r'(?:^|[.!?…:\n]\s*)$')


def introduced(m):
    return m[0] if m[2].lower() in PLACES | {'lume'} else m[1] + '[private]'


def without_surnames(text, introduced=False):
    """What comes after a first name: "e é chato" from " da silva e é chato". introduced: the words before said that this is a name, so any word can be a surname."""
    while True:
        m = re.match(r"(\s+(?:d[aeo]s?\s+)?)([^\W\d_][\w'’-]*)", text)
        if not m or m[2].lower() in WORDS or LAUGH.fullmatch(m[2]):
            return text
        if not (introduced or m[1].strip() or m[2][0].isupper() or plain(m[2]) in NAMES):
            return text
        text = text[m.end():]


def erase(text, name, is_name=lambda m, done: True, introduced=False):
    """Every match of name becomes [private], with its surnames. The first group, if there is one, stays."""
    done = ''
    while m := name.search(text):
        if is_name(m, done):
            done, text = done + text[:m.start()] + (m[1] if name.groups else '') + '[private]', without_surnames(text[m.end():], introduced)
        else:
            done, text = done + text[:m.end()], text[m.end():]
    return done + text


def unknown(m):
    """A word with a capital letter that is in none of her phrases is probably a name."""
    before, run = m.string[:m.start()], m[0]
    kept = ''
    if START.search(before):  # the first word of a sentence always has a capital: "Sou de Springfield"
        first = re.match(rf"{CAPITAL}(?:\s+(?:d[aeo]s?\s+)?|$)", run)
        if first[0].split()[0].lower() in WORDS or first[0] == run:
            kept, run = first[0], run[first.end():]
    words = re.findall(CAPITAL, run)
    if all(w.lower() in WORDS for w in words) or MEDIA.search(before + kept) or TASTE.search(before + kept):
        return m[0]
    return kept + '[private]'


def common_name(m, done):
    """"maria me ligou", "karen is my boss", but not "ave maria" or "I watch Jessica Jones"."""
    before = done + m.string[:m.start()]
    return plain(m[0]) in NAMES and not SAINT.search(before) and not IN_MEDIA.search(before)


def without(text, personal):
    """personal: the names and the town from the conversation, and what private() took out of earlier messages."""
    for word in filter(None, personal):
        text = erase(text, re.compile(rf"\b{re.escape(word)}\b", re.I))
    return re.sub(r'\[private\](?: \[private\])+', '[private]', text)


def private(text, personal=()):
    """What may be saved of a message."""
    text = without(mask(text), personal)
    text = erase(text, CALLED, lambda m, done: m[2].lower() not in WORDS and not IS_A_THING.search(done + m.string[:m.start()]), True)
    text = INTRODUCED.sub(introduced, HANDLE.sub('[private]', text))
    text = FIRST_PART.sub(lambda m: m[0] if m[1].lower() in WORDS else '[private]', erase(text, WORD, common_name))
    return RUN.sub(unknown, text)


def erased(message, saved):
    """The names that private() took out of a message. Lume can say them back later, and her answers are saved too."""
    return {w for w in map(str.lower, WORD.findall(message)) if len(w) > 1 and w not in WORDS} - set(WORD.findall(saved.lower()))
