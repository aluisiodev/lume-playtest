"""Reference implementation of what the C# code does."""
import re, unicodedata, numpy as np, onnxruntime as ort
SHORTHAND = dict(p.split('=') for p in (
    "vc=você|vcs=vocês|q=que|oq=o que|pq=por que|n=não|ñ=não|hj=hoje|blz=beleza|"
    "vlw=valeu|vlww=valeu|obg=obrigado|obgd=obrigado|brigado=obrigado|brigadao=obrigado|brigadão=obrigado|tmj=valeu|cmg=comigo|"
    "ctg=contigo|ngm=ninguém|msm=mesmo|vdd=verdade|dms=demais|mt=muito|mto=muito|tb=também|tbm=também|"
    "qm=quem|qnd=quando|qro=quero|aq=aqui|vo=vou|iae=e aí|eae=e aí|iai=e aí|eai=e aí|"
    "cê=você|fds=fim de semana|pfv=por favor|pf=por favor|sdds=saudades|vsf=vai se ferrar|x1=jogar uma partida|u=you|r=are|"
    "ur=you're|youre=you're|im=i'm|dont=don't|cant=can't|whats=what's|thats=that's|idk=i don't know|rn=right now|"
    "pls=please|plz=please|ty=thank you|thx=thank you|tysm=thank you so much|tyvm=thank you very much|sup=what's up|wassup=what's up|wtf=what the hell|"
    "gimme=give me|1v1=play a match|gg=good game|brb=be right back|"
    "nn=não|agr=agora|fzr=fazer|dps=depois|dnv=de novo|gnt=gente|tlgd=tá ligado|tlg=tá ligado|pprt=de verdade|vms=vamos|vamo=vamos|sla=sei lá|hrs=horas|ent=então|tmb=também|gst=gosto|mds=meu deus|pqp=caramba|krl=caramba|slk=caramba|slc=caramba|flw=tchau|tendi=entendi|memo=mesmo|p=para").split('|'))
LAUGH = re.compile(r"(j?(?=[kas]*k[kas]*k)[kas]{4,}|j?k{2,}|(rs){2,}|rs|a?(ha){2,}h?|(he){2,}|lo+l|(lol)+|lma+o+|rofl)")
def _word(m):
    if LAUGH.fullmatch(m[0]): return ''
    w = re.sub(r'([^\W\d_])\1{2,}', r'\1', m[0])  # "heyyy" becomes "hey"
    return SHORTHAND.get(w, w)
def clean(s):
    """Lowercase, known characters only, chat shorthand written out and laughter removed."""
    s = unicodedata.normalize('NFC', s).lower().replace('’', "'")
    s = re.sub(r"[^a-z0-9áàâãéêíóôõúüç.,!?;:'\"()\-/+*=%&#@_$]", ' ', s)
    s = re.sub(r"[a-z0-9áàâãéêíóôõúüç]+", _word, s)
    return ' '.join(s.split())
def no_accents(s): return ''.join(c for c in unicodedata.normalize('NFD', s) if unicodedata.category(c) != 'Mn')
class Tok:
    def __init__(s, path):
        rows = [l.rstrip('\n').split('\t') for l in open(path, encoding='utf8')]
        s.id = {p: i for i, (p, _) in enumerate(rows)}; s.sc = [float(x) for _, x in rows]
        s.unk = min(s.sc) - 10; s.maxlen = max(map(len, s.id))
    def __call__(s, text, limit=64):
        ids = [0]
        for w in clean(text).split():
            w = '▁' + w; n = len(w); best = [0.0] + [-1e18] * n; back = [None] * (n + 1)
            for i in range(n):
                for j in range(i + 1, min(n, i + s.maxlen) + 1):
                    k = s.id.get(w[i:j]); v = s.sc[k] if k is not None else (s.unk if j == i + 1 else None)
                    if v is not None and best[i] + v > best[j]: best[j] = best[i] + v; back[j] = (i, 3 if k is None else k)
            seq = []; j = n
            while j: i, k = back[j]; seq.append(k); j = i
            for k in reversed(seq):
                if not (k == 3 and ids[-1] == 3): ids.append(k)
        return ids[:limit - 1] + [2]
class Encoder:
    def __init__(s, folder, name='lume_encoder.onnx'):
        o = ort.SessionOptions(); o.intra_op_num_threads = 2
        s.tok = Tok(folder + '/lume_vocab.txt'); s.ses = ort.InferenceSession(folder + '/' + name, o)
    def __call__(s, texts):
        out = []
        for t in texts:
            ids = np.array([s.tok(t)], dtype=np.int64); d = dict(input_ids=ids, attention_mask=np.ones_like(ids), token_type_ids=np.zeros_like(ids))
            u = s.ses.run(None, {i.name: d[i.name] for i in s.ses.get_inputs()})[0][0].mean(0); out.append(u / np.linalg.norm(u))
        return np.array(out, dtype=np.float32)
def read(path): return [l.rstrip('\n').split('\t') for l in open(path, encoding='utf8')][1:]
