# Lume playtest

A small web page where people chat with Lume, the AI of a game in development. Lume understands English and Portuguese with a small language model that runs offline, and answers with hand-written lines. No large language model is involved.

## How it works

1. `lume_privacy.py` looks for e-mails and long numbers. They are erased before anything is saved. No filter catches everything, so messages are also checked by hand before any of them is published.
2. `lume_nlp.py` turns the message into a vector, and a small layer trained for Lume picks one of its topics.
3. `lume_conversation.py` chooses a line, remembers what was said and asks when it is not sure.
4. `server.py` serves the page and stores the message, topic, reply, rating and consent in Postgres.

## Run it

```
pip install -r requirements.txt
DATABASE_URL=postgresql://... python server.py
```

`render.yaml` creates a free service and database on Render. The free database expires 30 days after it is created.

## Privacy

There are no accounts, and the app does not store names or network addresses. To stop abuse it counts requests per visitor, only in memory, under a scrambled code that changes at every start. Messages are not in this repository. Only messages from people who agreed (`share`) may ever be published, after a manual check for personal details.

## License

The code is under the [MIT License](LICENSE). **Lume's lines, face and character are not**: see [LICENSE-LUME.md](LICENSE-LUME.md). Third-party work is listed in [THIRD_PARTY.md](THIRD_PARTY.md).
