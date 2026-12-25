# Lume playtest

A small web page where people chat with Lume, the AI of a game in development. Lume understands English and Portuguese, slang and swear words included, and answers with hand-written lines. No large language model is involved.

**The language model is ours, trained from scratch, and free to use in your own game or bot: see [nlp/](nlp/).**

## How it works

1. `lume_privacy.py` looks for e-mails and long numbers, and `lume_names.py` for names of people, towns, schools and companies. They are erased before anything is saved. No filter catches everything, so messages are also checked by hand before any of them is published.
2. `nlp/word_reader.py` guesses the topic of the message in about a millisecond, on a normal processor.
3. `lume_notes.py` keeps notes during the conversation: pets, names, work, likes, plans and who "he" or "she" is. The notes are only in memory.
4. `lume_conversation.py` chooses a line that fits the message and the notes, and asks when it is not sure.
5. `server.py` serves the page and stores the message, topic, reply, rating, reason, what the player meant, consent, version of the code and source in Postgres. The source is what comes after `?from=` in the link, such as `?from=reddit`. Without the database she still answers, and the page says that nothing was saved. `/healthz/database` tells if the database works.

## Run it

```
pip install -r requirements.txt
DATABASE_URL=postgresql://... python server.py
```

Tests, on an empty database: `python tests.py`. They also run on every pull request.

A copy of all messages, and the way back into an empty database. Copies are private and stay out of git:

```
python backup.py save exports/messages.jsonl
python backup.py restore exports/messages.jsonl
```

To copy the real database from your own computer:

1. On Render, open the database and add your IP address to its [inbound IP rules](https://render.com/docs/inbound-ip-rules).
2. Copy the External Database URL into `DATABASE_URL` and run `save`. Never commit that address: it has the password.
3. Change `DATABASE_URL` to an empty test database and run `restore`. Both print the same number of messages.
4. Take your IP address off the rules.

`render.yaml` creates a free service and database on Render. The free database expires 30 days after it is created.

## Privacy

There are no accounts, and the app does not store network addresses. Names and towns that Lume recognizes are erased before a message is saved, but some can slip through, such as less common names without a capital letter or at the start of a sentence (the common ones are in `names.txt`). Bands, games and shows can also be erased by mistake when nothing says what they are. So the page asks people not to write real names. People can delete their messages while the page is open. To stop abuse it counts requests per visitor, only in memory, under a scrambled code that changes at every start. Messages help find what Lume and [Pocket NPC](https://github.com/aluisiodev/pocket-npc) do not understand yet. The [demo of Pocket NPC](https://aluisiodev.github.io/pocket-npc/) sends its messages here too, only when the visitor ticks the box, and they go through the same filter. Messages are not in this repository. The words in them are not copied into the phrases. Only messages from people who agreed (`share`) may ever be published, after a manual check for personal details.

## License

The code and everything in `nlp/` are under the [MIT License](LICENSE). **Lume's lines, face and character are not**: see [LICENSE-LUME.md](LICENSE-LUME.md). The fonts are listed in [THIRD_PARTY.md](THIRD_PARTY.md).
