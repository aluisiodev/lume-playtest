"""Lume playtest: serves the chat page, answers messages and stores them, without personal data, in Postgres."""
import collections
import json
import os
import re
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import psycopg

from lume_conversation import Brain, Conversation
from lume_nlp import Encoder
from lume_privacy import mask

HERE = os.path.dirname(os.path.abspath(__file__))
STATIC = HERE + '/static'
TYPES = {'html': 'text/html; charset=utf-8', 'png': 'image/png'}
MAX_BODY, MAX_TEXT, MAX_PLAYERS, PER_MINUTE = 2000, 200, 300, 30
SESSION = re.compile(r'[a-f0-9]{32}')

brain = Brain(HERE + '/model', Encoder(HERE + '/model'))
players = collections.OrderedDict()  # session -> (Conversation, times of the last messages)
lock = threading.Lock()


def database(sql, values=()):
    with psycopg.connect(os.environ['DATABASE_URL'], connect_timeout=10) as db:
        return db.execute(sql, values)


def answer(session, message, language):
    with lock:
        talk, times = players.pop(session, None) or (Conversation(brain), collections.deque(maxlen=PER_MINUTE))
        players[session] = talk, times
        while len(players) > MAX_PLAYERS:
            players.popitem(last=False)
        if len(times) == PER_MINUTE and time.time() - times[0] < 60:
            return None
        times.append(time.time())
        return talk.reply(message, language == 'pt')


class Handler(BaseHTTPRequestHandler):
    def send(self, status, body, kind='application/json'):
        self.send_response(status)
        self.send_header('Content-Type', kind)
        self.send_header('Content-Length', str(len(body)))
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('X-Robots-Tag', 'noindex')
        self.end_headers()
        if self.command != 'HEAD':
            self.wfile.write(body)

    def send_json(self, status, data):
        self.send(status, json.dumps(data, ensure_ascii=False).encode())

    def do_GET(self):
        path = self.path.split('?')[0]
        if path == '/healthz':
            return self.send_json(200, {'ok': True})
        name = 'index.html' if path == '/' else path[1:]
        if name not in os.listdir(STATIC):
            return self.send_json(404, {'error': 'not found'})
        with open(f'{STATIC}/{name}', 'rb') as f:
            self.send(200, f.read(), TYPES[name.rsplit('.', 1)[1]])

    do_HEAD = do_GET

    def read_json(self):
        size = int(self.headers.get('Content-Length') or 0)
        if not 0 < size <= MAX_BODY:
            raise ValueError('size')
        data = json.loads(self.rfile.read(size))
        if not isinstance(data, dict) or not SESSION.fullmatch(str(data.get('session'))):
            raise ValueError('session')
        return data

    def do_POST(self):
        try:
            data = self.read_json()
            if self.path == '/api/message':
                self.message(data)
            elif self.path == '/api/rating':
                self.rating(data)
            else:
                self.send_json(404, {'error': 'not found'})
        except (ValueError, KeyError, TypeError):
            self.send_json(400, {'error': 'bad request'})

    def message(self, data):
        text, language, share = data['text'], data['language'], data.get('share') is True
        if not isinstance(text, str) or language not in ('en', 'pt'):
            raise ValueError
        text = text.replace('\0', '').strip()[:MAX_TEXT]
        if not text:
            raise ValueError
        result = answer(data['session'], text, language)
        if result is None:
            return self.send_json(429, {'error': 'too many messages'})
        line, reply, reading = result
        reading = reading or {}
        saved = None
        try:
            saved = database(
                'insert into messages (session, language, text, intent, score, guess, line_id, reply, share) values (%s,%s,%s,%s,%s,%s,%s,%s,%s) returning id',
                (data['session'], language, mask(text), line['intent'], reading.get('score'), reading.get('guess'), line['id'], reply, share)).fetchone()[0]
        except psycopg.Error as e:
            print('could not save:', type(e).__name__, file=sys.stderr, flush=True)
        self.send_json(200, {'id': saved, 'text': reply, 'expression': line['expression']})

    def rating(self, data):
        if type(data['id']) is not int or type(data['good']) is not bool:
            raise ValueError
        try:
            database('update messages set good = %s where id = %s and session = %s', (data['good'], data['id'], data['session']))
        except psycopg.Error:
            return self.send_json(503, {'error': 'not saved'})
        self.send_json(200, {'ok': True})

    def log_message(self, *args):
        pass  # no visitor addresses in the logs


if __name__ == '__main__':
    database('''create table if not exists messages (
        id bigint generated always as identity primary key, at timestamptz not null default now(),
        session text not null, language text not null, text text not null, intent text not null,
        score real, guess text, line_id text not null, reply text not null, good boolean)''')
    # True only when the player agreed to have the message published.
    database('alter table messages add column if not exists share boolean not null default false')
    ThreadingHTTPServer(('0.0.0.0', int(os.environ.get('PORT', 8000))), Handler).serve_forever()
