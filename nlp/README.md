# Word reader

A tiny, free language model that guesses what a short chat message is about. Made for characters in games and small bots, in **English and Brazilian Portuguese**, with the way people really type: slang, typos, shorthand and swear words.

```
$ python word_reader.py "bro im hungry af" "cê tá viva?" "what is a router"
Hunger (49%)
Alive (56%)
Unknown (26%)
```

- **Ours from top to bottom.** Trained from scratch on more than 29,000 phrases written for it. No pretrained model, no scraped messages.
- **Offline and small.** One 7 MB file, about a millisecond per message on a normal processor. No graphics card, no server, no key.
- **No dependencies.** One Python file or one C# file, which works in Unity. Both give the same answers.
- **Not generative.** It never writes anything. It tells you the topic, and you write the answers.
- **Yours to change.** Add phrases or whole new intents and train again in seconds.

## Use it

Python 3.9 or newer:

```python
from word_reader import WordReader

reader = WordReader('model.bytes', 'intents.json')
reader.guess('are you alive?')      # ('Alive', chance)
reader.chances('are you alive?')    # the chance of every intent, in the order of reader.intents
```

C# (put `model.bytes` and `intents.json` in a Unity `Resources` folder, or read them any other way):

```csharp
[System.Serializable] class Info { public float minScore; public string[] intents; }

var info = JsonUtility.FromJson<Info>(Resources.Load<TextAsset>("intents").text);
var reader = new AIBox.WordReader(Resources.Load<TextAsset>("model").bytes, info.intents);
double[] chances = reader.Chances("are you alive?");  // below info.minScore, treat it as Unknown
```

## Teach it something new

The phrases are in `phrases/`, one per line: intent, language, text. Add yours, then:

```
pip install numpy scipy scikit-learn
python train.py
```

To start from zero with your own intents, make a folder with your own `.tsv` files and run `python train.py my_phrases/ my.bytes my.json`. Some 30 different phrases per intent are a good start. Keep an intent called `Unknown` with messages about anything else, so the model learns to say that it does not know.

## How it works

Every message is broken into words, pairs of words and pieces of words. Each one falls into one of 65,536 buckets, and rare buckets count more. Every intent has one weight per bucket, learned with logistic regression. That is all: it reads words, not meaning, so a sentence with no familiar words becomes `Unknown`.

## How good is it

Measured on December 24, 2026, with this model (110 topics). Messages that are also in the training phrases were left out:

| Test | English | Portuguese |
|---|---|---|
| Conversations with invented players | 70% (292 of 416) | 66% (256 of 386) |
| Slang, swear words and words with two meanings | 81% (201 of 248) | 88% (121 of 138) |

A message can have more than one right topic. The messages are in the [Pocket NPC tests](https://github.com/aluisiodev/pocket-npc/tree/main/Tests~/data). They were written by the same author as the phrases, so expect less with real people. Negation is a known weak point: "i am not sad" is often read as sadness.

## Good to know

- The phrases include insults and swear words, because players use them. Slurs were left out.
- `Crisis` means that someone may be talking about hurting themselves. It is not a medical tool and it will miss some messages. If you use it, show real help, never a joke.
- The phrases talk to a character called Lume. The name and the character belong to her game, but the phrases are free to use.

## License

[MIT](LICENSE). Free for anything, games you sell included. Please keep the copyright notice.
