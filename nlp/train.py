"""Trains the word reader from scratch, in seconds, on a normal computer.

    pip install numpy scipy scikit-learn
    python train.py                               # phrases/*.tsv -> model.bytes and intents.json
    python train.py my_phrases/ my.bytes my.json  # your own intents

Each .tsv file has a header and the columns intent, language (en, pt or any other) and text. Name an intent Unknown and fill it with
messages about anything else, so the model learns to say that it does not know."""
import glob
import json
import os
import random
import sys
from collections import Counter

import numpy as np
from scipy.sparse import csr_matrix
from sklearn.linear_model import SGDClassifier

from word_reader import BUCKETS, clean, features

MIN_SCORE = 0.13  # below this the answer is Unknown
UNKNOWN_WEIGHT = 2  # it covers far more ground than any other intent
BEFORE = {'pt': 'mano |cara |então |ei |lume |ah |tipo |pô |mas |nossa |puts |eita |oxe |amiga |mulher |gata |mds |senhor |pqp |krl |porra |caralho ',
          'en': 'hey |so |lol |um |lume |well |like |but |okay |yo |bro |bruh |dude |girl |omg |damn |shit |fuck |holy shit |wtf '}
AFTER = {'pt': ' lume| mano| hein| viu| né| cara| kkk| amiga| gata| mds| senhor| pprt| pqp| krl| porra| caralho| pra caralho',
         'en': ' lume| lol| man| tbh| ngl| haha| please| bro| dude| girl| omg| fr| af| damn| as hell'}


def read(folder):
    rows = {}
    for path in sorted(glob.glob(os.path.join(folder, '*.tsv'))):
        with open(path, encoding='utf8') as f:
            for line in f.read().splitlines()[1:]:
                intent, language, text = line.split('\t')[:3]
                rows.setdefault((clean(text), language), (intent, language, text))
    return list(rows.values())


def noisy(text, language):
    """The same phrase the way people type it: a filler word, a typo. Always the same one, so new phrases do not change the others."""
    dice = random.Random(text)
    chance = dice.random()
    if chance < .35 and language in BEFORE:
        text = dice.choice(BEFORE[language].split('|')) + text
    elif chance < .65 and language in AFTER:
        text += dice.choice(AFTER[language].split('|'))
    if dice.random() < .35 and len(text) >= 6:
        i = dice.randrange(1, len(text) - 1)
        text = dice.choice([text[:i] + text[i + 1:], text[:i] + text[i + 1] + text[i] + text[i + 2:], text[:i] + text[i] + text[i:]])
    return text


def train(rows):
    """Returns (intents, rarity, bias, weights)."""
    found = [features(text) for _, _, text in rows] + [features(noisy(text, language)) for _, language, text in rows]
    y = np.array([row[0] for row in rows] * 2)
    buckets = np.concatenate([np.array(f, int) for f in found])
    rarity = (np.log((1 + len(y)) / (1 + np.bincount(buckets, minlength=BUCKETS))) + 1).astype(np.float32)
    values = [rarity[f].astype(float) for f in found]
    values = np.concatenate([v / max(np.sqrt(v @ v), 1e-9) for v in values])
    x = csr_matrix((values, buckets, np.cumsum([0] + [len(f) for f in found])), shape=(len(y), BUCKETS))
    count = Counter(y)
    weight = {i: len(y) / (len(count) * n) * (UNKNOWN_WEIGHT if i == 'Unknown' else 1) for i, n in count.items()}
    model = SGDClassifier(loss='log_loss', alpha=1e-5, max_iter=30, class_weight=weight, random_state=0, n_jobs=-1).fit(x, y)
    return [str(i) for i in model.classes_], rarity, model.intercept_.astype(np.float32), model.coef_.T


def save(model_path, intents_path, intents, rarity, bias, weights):
    limit = np.maximum(np.quantile(abs(weights[abs(weights).max(1) > 0]), .9999, axis=0), 1e-6)
    scale = (limit / 127).astype(np.float32)
    small = np.clip(np.round(weights / scale), -127, 127).astype(np.int8)
    with open(model_path, 'wb') as f:
        for part in (rarity.astype('<f4'), bias.astype('<f4'), scale.astype('<f4'), small):
            f.write(part.tobytes())
    with open(intents_path, 'w', encoding='utf8') as f:
        json.dump({'minScore': MIN_SCORE, 'intents': intents}, f, indent=1)


if __name__ == '__main__':
    here = os.path.dirname(os.path.abspath(__file__))
    folder, model_file, intents_file = sys.argv[1:4] if len(sys.argv) > 3 else (here + '/phrases', here + '/model.bytes', here + '/intents.json')
    phrases = read(folder)
    result = train(phrases)
    save(model_file, intents_file, *result)
    print(len(phrases), 'phrases,', len(result[0]), 'intents')
