"""Erases names of people, towns, schools and companies before a message is saved. It misses some: see README.md."""
import os
import re

from lume_privacy import mask

NAMES = set('maria josé carlos marcos roberto jorge rocha george sam bob rex'.split())  # in her phrases, but still names
# "I'm Brazilian" and "sou do Brasil" have no name
PLACES = set('brazilian american canadian british english irish scottish australian indian mexican german french italian spanish portuguese polish '
             'russian chinese japanese korean african european christian muslim jewish catholic buddhist brasil brazil portugal'.split())
with open(os.path.dirname(os.path.abspath(__file__)) + '/nlp/phrases/topics.tsv', encoding='utf8') as phrases:
    WORDS = {w for w in re.findall(r"[\w'’]+", phrases.read()) if w.islower()} - NAMES | PLACES | {'lume'}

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
# "gosto de Radiohead", "I watch Bojack Horseman", "jogo Hades e Sekiro"
TASTE = re.compile(rf"(?i:\b(?:(?:gost\w+|curt\w+)(?: muito| mais| demais)? de|(?:jog(?:o|a|ando|uei|ava|ar)|assist\w+|zer(?:ei|ar|ando))(?: a?[oa]s?)?|ou(?:ço|vindo|vir|vi)|escut\w+"
                   rf"|play(?:ed|ing)?|watch(?:ed|ing)?|listen(?:ed|ing)? to|fan of|fã d[eao]|{THING}(?: favorit[oa]| preferid[oa])?(?: (?:called|named|chamad[oa]|d[ao]|is|é))?)\s+)(?:{CAPITAL}{MORE}\s*(?:,|\be\b|\band\b|\bou\b|\bor\b)\s*)*$")
START = re.compile(r'(?:^|[.!?…:\n]\s*)$')


def introduced(m):
    return m[0] if m[2].lower() in PLACES else m[1] + '[private]'


def without_surnames(text):
    """What comes after a first name, without "da silva" or "souza", but with "e é chato"."""
    while True:
        surname = re.match(r"\s+(?:d[aeo]s?\s+)?([^\W\d_][\w'’-]*)", text)
        if not surname or surname[1].lower() in WORDS:
            return text
        text = text[surname.end():]


def erase(text, name, is_name=lambda m, done: True):
    """Every match of name becomes [private], with its surnames. The first group, if there is one, stays."""
    done = ''
    while m := name.search(text):
        if is_name(m, done):
            done, text = done + text[:m.start()] + (m[1] if name.groups else '') + '[private]', without_surnames(text[m.end():])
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
    if all(w.lower() in WORDS for w in words) or TASTE.search(before + kept):
        return m[0]
    return kept + '[private]'


def private(text, personal=()):
    """What may be saved. personal: the names and the town that she remembers from the conversation."""
    text = mask(text)
    for word in filter(None, personal):
        text = erase(text, re.compile(rf"\b{re.escape(word)}\b", re.I))
    text = erase(text, CALLED, lambda m, done: m[2].lower() not in WORDS and not IS_A_THING.search(done + m.string[:m.start()]))
    text = INTRODUCED.sub(introduced, HANDLE.sub('[private]', text))
    return RUN.sub(unknown, text)
