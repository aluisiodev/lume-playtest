"""Guesses what a short chat message is about. No dependencies, no network, about 1 ms per message.

    from word_reader import WordReader
    reader = WordReader('model.bytes', 'intents.json')
    reader.guess('are you alive?')   # ('Alive', 0.93)

The model looks at words, pairs of words and pieces of words. WordReader.cs follows the same rules and gives the same answers."""
import json
import math
import re
import sys
import unicodedata
from array import array

# Chat shorthand, English and Portuguese, written out before the message is read.
SHORTHAND = dict(pair.split('=') for pair in (
    "vc=você|vcs=vocês|q=que|oq=o que|pq=por que|n=não|ñ=não|hj=hoje|blz=beleza|"
    "vlw=valeu|vlww=valeu|obg=obrigado|obgd=obrigado|brigado=obrigado|brigadao=obrigado|brigadão=obrigado|tmj=valeu|cmg=comigo|"
    "ctg=contigo|ngm=ninguém|msm=mesmo|vdd=verdade|dms=demais|mt=muito|mto=muito|tb=também|tbm=também|"
    "qm=quem|qnd=quando|qro=quero|aq=aqui|vo=vou|iae=e aí|eae=e aí|iai=e aí|eai=e aí|"
    "cê=você|fds=fim de semana|pfv=por favor|pf=por favor|sdds=saudades|vsf=vai se foder|x1=jogar uma partida|u=you|r=are|"
    "ur=you're|youre=you're|im=i'm|dont=don't|cant=can't|whats=what's|thats=that's|idk=i don't know|rn=right now|"
    "pls=please|plz=please|ty=thank you|thx=thank you|tysm=thank you so much|tyvm=thank you very much|sup=what's up|wassup=what's up|wtf=what the fuck|"
    "gimme=give me|1v1=play a match|gg=good game|brb=be right back|"
    "nn=não|agr=agora|fzr=fazer|dps=depois|dnv=de novo|gnt=gente|tlgd=tá ligado|tlg=tá ligado|pprt=de verdade|vms=vamos|vamo=vamos|sla=sei lá|"
    "hrs=horas|ent=então|tmb=também|gst=gosto|mds=meu deus|pqp=puta que pariu|krl=caralho|slk=cê é louco|slc=cê é louco|flw=tchau|tendi=entendi|memo=mesmo|p=para|"
    "crl=caralho|crlh=caralho|krlh=caralho|carai=caralho|caraio=caralho|karalho=caralho|prr=porra|poha=porra|fdp=filho da puta|vtnc=vai tomar no cu|vtmnc=vai tomar no cu|tmnc=vai tomar no cu|"
    "vsfd=vai se foder|plmdds=pelo amor de deus|pfvr=por favor|msg=mensagem|tds=todos|td=tudo|tdo=tudo|qlqr=qualquer|ctz=com certeza|obv=óbvio|qdo=quando|qto=quanto|mlr=melhor|mlk=moleque|"
    "mn=mano|véi=mano|vei=mano|vey=mano|veyr=mano|wpp=whatsapp|rlx=relaxa|sqn=só que não|nd=nada|lgl=legal|sdd=saudade|ngc=negócio|bgl=negócio|dmr=demorou|fmz=firmeza|bjs=beijos|cpa=se pá|bapho=bafo|mó=muito|"
    "omg=oh my god|omfg=oh my fucking god|ffs=for fuck's sake|fml=fuck my life|stfu=shut the fuck up|gtfo=get the fuck out|tf=the fuck|af=as fuck|asf=as fuck|idc=i don't care|idgaf=i don't give a fuck|"
    "ily=i love you|ilysm=i love you so much|gn=good night|gm=good morning|hbu=how about you|wbu=what about you|wyd=what are you doing|hru=how are you|nvm=never mind|bc=because|cuz=because|ofc=of course|"
    "lmk=let me know|jk=just kidding|np=no problem|ttyl=talk to you later|g2g=got to go|gtg=got to go|cya=see you|rly=really|srsly=seriously|ppl=people|dw=don't worry|wdym=what do you mean|ikr=i know right|"
    "ngl=not gonna lie|tbh=to be honest|btw=by the way|imo=in my opinion|fr=for real|bf=boyfriend|gf=girlfriend|bff=best friend|abt=about|tmrw=tomorrow|istg=i swear to god|yk=you know|prolly=probably").split('|'))
LAUGH = re.compile(r'(j?(?=[kas]*k[kas]*k)[kas]{4,}|j?k{2,}|(rs){2,}|rs|a?(ha){2,}h?|(he){2,}|lo+l|(lol)+|lma+o+|rofl)')
BUCKETS = 65536


def _write_out(match):
    if LAUGH.fullmatch(match[0]):
        return ''
    word = re.sub(r'([^\W\d_])\1{2,}', r'\1', match[0])  # "heyyy" becomes "hey"
    return SHORTHAND.get(word, word)


def clean(text):
    """Lowercase, known characters only, chat shorthand written out and laughter removed; accents are kept."""
    text = unicodedata.normalize('NFC', text).lower().replace('\u2019', "'")
    text = re.sub(r"[^a-z0-9áàâãéêíóôõúüç.,!?;:'\"()\-/+*=%&#@_$]", ' ', text)
    return ' '.join(re.sub(r'[a-z0-9áàâãéêíóôõúüç]+', _write_out, text).split())


def no_accents(text):
    return ''.join(c for c in unicodedata.normalize('NFD', text) if unicodedata.category(c) != 'Mn')


def features(text):
    """Which of the 65,536 buckets the message falls into."""
    words = re.findall('[a-z0-9]+|[?!]', no_accents(clean(text)))
    found = set()

    def add(piece):
        h = 2166136261  # FNV-1a, 32 bits
        for c in piece.encode():
            h = (h ^ c) * 16777619 & 0xffffffff
        found.add((h ^ h >> 15) % BUCKETS)

    for word in words:
        add('w' + word)
        word = f' {word} '
        for n in (3, 4, 5):
            for i in range(len(word) - n + 1):
                add(word[i:i + n])
    for a, b in zip(['^'] + words, words + ['$']):
        add(f'b{a} {b}')
    return sorted(found)


class WordReader:
    """model.bytes: rarity of each bucket, then bias and scale of each intent (float32), then the weights (int8), bucket by bucket."""

    def __init__(self, model, intents):
        with open(intents, encoding='utf8') as f:
            info = json.load(f)
        self.intents, self.min_score = info['intents'], info['minScore']
        with open(model, 'rb') as f:
            data = f.read()
        n = len(self.intents)
        numbers = array('f', data[:4 * (BUCKETS + 2 * n)])
        if sys.byteorder == 'big':
            numbers.byteswap()
        self.rarity, self.bias, self.scale = numbers[:BUCKETS], numbers[BUCKETS:BUCKETS + n], numbers[BUCKETS + n:]
        self.weights = memoryview(data)[4 * (BUCKETS + 2 * n):].cast('b')
        if len(self.weights) != BUCKETS * n:
            raise ValueError('the model and the intents do not match')

    def vector(self, text):
        """bucket -> how much it says about the message. Rare pieces count more."""
        found = features(text)
        length = max(math.sqrt(sum(self.rarity[k] * self.rarity[k] for k in found)), 1e-9)
        return {k: self.rarity[k] / length for k in found}

    def chances(self, text):
        """The chance of each intent, in the order of self.intents. They add up to 1."""
        n = len(self.intents)
        total = [0.0] * n
        for k, value in self.vector(text).items():
            total = [t + value * w for t, w in zip(total, self.weights[k * n:k * n + n])]
        chances = [1 / (1 + math.exp(-(t * s + b))) for t, s, b in zip(total, self.scale, self.bias)]
        whole = sum(chances)
        return [c / whole for c in chances]

    def guess(self, text):
        """(intent, chance). Unknown when even the best one is below the minimum score."""
        chances = self.chances(text)
        best = max(chances)
        return (self.intents[chances.index(best)] if best >= self.min_score else 'Unknown'), best


if __name__ == '__main__':
    import os
    here = os.path.dirname(os.path.abspath(__file__))
    reader = WordReader(here + '/model.bytes', here + '/intents.json')
    for message in sys.argv[1:] or iter(lambda: input('> '), ''):
        print('{} ({:.0%})'.format(*reader.guess(message)))
