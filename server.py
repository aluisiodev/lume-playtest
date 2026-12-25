"""Lume playtest: serves the chat page, answers messages and stores them, without personal data, in Postgres."""
import base64
import collections
import hashlib
import ipaddress
import json
import os
import re
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import psycopg

from lume_conversation import Brain, Conversation
from lume_names import erased, private, without
from lume_privacy import mask, normal

HERE = os.path.dirname(os.path.abspath(__file__))
STATIC = HERE + '/static'
TYPES = {'html': 'text/html; charset=utf-8', 'png': 'image/png', 'woff2': 'font/woff2'}
MAX_BODY, MAX_TEXT, MAX_PLAYERS = 2000, 200, 2000
LIMITS = {'GET': (120, 600), 'POST': (30, 60)}  # requests per visitor, in how many seconds
SESSION = re.compile(r'[a-f0-9]{32}')
SOURCE = re.compile(r'[a-z0-9-]{1,20}')  # ?from=reddit in the link
VERSION = os.environ.get('RENDER_GIT_COMMIT', '')[:7] or None
DEMO = 'https://aluisiodev.github.io'  # the Pocket NPC demo sends messages here when the visitor ticks the box
DEMO_PATHS = ('/api/demo', '/api/delete')
CHARACTERS = re.compile(r'\b(?:Mira|Pip)\b', re.I)  # of the demo: not names of people
TOPIC = re.compile(r'[A-Za-z0-9]{1,40}')
REASONS = ('topic', 'forgot', 'strange', 'other')  # why an answer made no sense
SALT = os.urandom(16)  # new at every start, so a visitor code never leads back to an address


def policy():
    """Only the script and style written in index.html may run."""
    with open(STATIC + '/index.html', encoding='utf8') as f:
        page = f.read()
    def allow(tag):
        code = re.search(f'<{tag}>(.*?)</{tag}>', page, re.S)[1]
        return f"{tag}-src 'sha256-{base64.b64encode(hashlib.sha256(code.encode()).digest()).decode()}'"
    return (f"default-src 'none'; {allow('script')}; {allow('style')}; img-src 'self'; font-src 'self'; connect-src 'self'; "
            "base-uri 'none'; form-action 'none'; frame-ancestors 'none'")


POLICY = policy()

brain = Brain(HERE)
players = collections.OrderedDict()  # session -> (Conversation, names erased from the messages)
lock = threading.Lock()
visits = {method: (0, {}) for method in LIMITS}  # method -> (current period, visitor -> requests); memory only
visits_lock = threading.Lock()


def allowed(address, method):
    """Counts the request. False when this visitor already made too many."""
    network = ipaddress.ip_network(address)
    if network.version == 6:
        network = network.supernet(new_prefix=64)  # one home connection owns all these addresses
    visitor = hashlib.blake2b(network.network_address.packed, key=SALT, digest_size=8).digest()
    most, seconds = LIMITS[method]
    period = time.time() // seconds
    with visits_lock:
        if visits[method][0] != period:
            visits[method] = period, {}
        counts = visits[method][1]
        counts[visitor] = counts.get(visitor, 0) + 1
        return counts[visitor] <= most


def database(sql, values=()):
    with psycopg.connect(os.environ['DATABASE_URL'], connect_timeout=5) as db:
        return db.execute(sql, values)


def answer(session, message, language):
    with lock:
        talk, names = players.pop(session, None) or (Conversation(brain), set())
        if talk.last is None:
            talk.open(language == 'pt')  # static/index.html shows the same line
        players[session] = talk, names
        while len(players) > MAX_PLAYERS:
            players.popitem(last=False)
        line, reply, reading = talk.reply(message, language == 'pt')
        saved = private(message, [talk.name, *talk.notes.personal(), *names])
        names |= erased(message, saved)
        return line, reply, reading, saved, mask(without(reply, [talk.name, *talk.notes.personal(), *names]))


class Handler(BaseHTTPRequestHandler):
    timeout = 10  # seconds waiting for a slow visitor
    server_version, sys_version = 'lume', ''

    def too_many(self, method):
        # Render's proxy (Cloudflare) writes this header. Visitors can fake X-Forwarded-For, but not this one.
        address = self.headers.get('CF-Connecting-IP') or self.client_address[0]
        if allowed(address, method):
            return False
        self.send_json(429, {'error': 'too many requests'})
        return True

    def send(self, status, body, kind='application/json', cache='no-cache'):
        self.send_response(status)
        self.send_header('Content-Type', kind)
        self.send_header('Content-Length', str(len(body)))
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('X-Robots-Tag', 'noindex')
        self.send_header('Content-Security-Policy', POLICY)
        self.send_header('Referrer-Policy', 'no-referrer')
        self.send_header('Cache-Control', cache)
        if self.path in DEMO_PATHS:
            self.send_header('Vary', 'Origin')
            if self.headers.get('Origin') == DEMO:
                self.send_header('Access-Control-Allow-Origin', DEMO)
                self.send_header('Access-Control-Allow-Headers', 'Content-Type')
                self.send_header('Access-Control-Max-Age', '86400')
        self.end_headers()
        if self.command != 'HEAD':
            self.wfile.write(body)

    def send_json(self, status, data):
        self.send(status, json.dumps(data, ensure_ascii=False).encode())

    def do_GET(self):
        path = self.path.split('?')[0]
        if path == '/healthz':
            return self.send_json(200, {'ok': True})
        if self.too_many('GET'):
            return
        if path == '/healthz/database':  # apart, so the chat stays up when the database is down
            return self.change('select 1 from messages limit 1')
        name = 'index.html' if path == '/' else path[1:]
        if name not in os.listdir(STATIC):
            return self.send_json(404, {'error': 'not found'})
        with open(f'{STATIC}/{name}', 'rb') as f:
            self.send(200, f.read(), TYPES[name.rsplit('.', 1)[1]], 'no-cache' if name == 'index.html' else 'public, max-age=86400')

    do_HEAD = do_GET

    def do_OPTIONS(self):
        """The browser asks if the demo may send its messages."""
        if not self.too_many('GET'):
            self.send_json(200 if self.path in DEMO_PATHS else 404, {})

    def read_json(self):
        size = int(self.headers.get('Content-Length') or 0)
        if not 0 < size <= MAX_BODY:
            raise ValueError('size')
        body = self.rfile.read(size)
        if self.headers.get_content_type() != 'application/json':  # other sites cannot send this type for their visitors
            raise ValueError('type')
        data = json.loads(body)
        if not isinstance(data, dict) or not SESSION.fullmatch(str(data.get('session'))):
            raise ValueError('session')
        return data

    def do_POST(self):
        try:
            data = self.read_json()
            if self.too_many('POST'):
                return
            if self.path == '/api/message':
                self.message(data)
            elif self.path == '/api/demo':
                self.demo(data)
            elif self.path == '/api/rating':
                self.rating(data)
            elif self.path == '/api/meant':
                self.meant(data)
            elif self.path == '/api/delete':
                self.change('delete from messages where session = %s', (data['session'],))
            else:
                self.send_json(404, {'error': 'not found'})
        except (ValueError, KeyError, TypeError):
            self.send_json(400, {'error': 'bad request'})

    def message(self, data):
        text, language, share = data['text'], data['language'], data.get('share') is True
        source = data.get('source') if SOURCE.fullmatch(str(data.get('source'))) else None
        if not isinstance(text, str) or language not in ('en', 'pt'):
            raise ValueError
        text = normal(text.replace('\0', '')).strip()[:MAX_TEXT]
        if not text:
            raise ValueError
        line, reply, reading, text, saved_reply = answer(data['session'], text, language)
        reading = reading or {}
        crisis = line['intent'] == 'Crisis'  # someone may be in danger: the words are not kept and no rating is asked
        text = '[not saved]' if crisis else text
        saved = None
        try:
            saved = database(
                'insert into messages (session, language, text, intent, score, guess, line_id, reply, share, version, source) values (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) returning id',
                (data['session'], language, text, line['intent'], reading.get('score'), reading.get('guess'), line['id'], saved_reply, share, VERSION, source)).fetchone()[0]
        except psycopg.Error as e:
            print('could not save:', type(e).__name__, file=sys.stderr, flush=True)
        self.send_json(200, {'id': None if crisis else saved, 'text': reply, 'expression': line['expression'], 'saved': saved is not None})

    def demo(self, data):
        """A message from the Pocket NPC demo, with the topic that the package understood. Lume's own answer is not used."""
        text, language, who, topic, score = data['text'], data['language'], data['character'], data['topic'], data['score']
        if (not isinstance(text, str) or language not in ('en', 'pt') or who not in ('Mira', 'Pip')
                or not TOPIC.fullmatch(str(topic)) or type(score) not in (int, float) or not 0 <= score <= 1):
            raise ValueError
        text = normal(text.replace('\0', '')).strip()[:MAX_TEXT]
        if not text:
            raise ValueError
        line, _, _, text, _ = answer(data['session'], CHARACTERS.sub(lambda m: m[0].lower(), text), language)
        if line['intent'] == 'Crisis':  # not kept
            return self.send_json(200, {'ok': True})
        self.change("insert into messages (session, language, text, intent, score, line_id, reply, version, source) values (%s,%s,%s,%s,%s,%s,'',%s,'pocket-npc')",
                    (data['session'], language, text, topic, score, who, VERSION))

    def rating(self, data):
        if type(data['id']) is not int or type(data['good']) is not bool:
            raise ValueError
        reason = data.get('reason')
        if reason is not None and (data['good'] or reason not in REASONS):
            raise ValueError
        self.change('update messages set good = %s, reason = %s, meant = case when %s then meant end where id = %s and session = %s',
                    (data['good'], reason, reason == 'topic', data['id'], data['session']))

    def meant(self, data):
        """The player explains a message that she got wrong. She does not answer, unless it is about being in danger."""
        text, language = data['text'], data['language']
        if type(data['id']) is not int or not isinstance(text, str) or language not in ('en', 'pt'):
            raise ValueError
        text = normal(text.replace('\0', '')).strip()[:MAX_TEXT]
        if not text:
            raise ValueError
        with lock:
            talk, names = players.get(data['session'], (None, ()))
            alone = Conversation(brain)
            line, reply, _ = alone.reply(text, language == 'pt')
            personal = [*names, *(name for t in (talk, alone) if t for name in (t.name, *t.notes.personal()))]
        crisis = line['intent'] == 'Crisis'
        self.change('update messages set meant = %s where id = %s and session = %s',
                    ('[not saved]' if crisis else private(text, personal), data['id'], data['session']), help=reply if crisis else None)

    def change(self, sql, values=(), **more):
        try:
            database(sql, values)
        except psycopg.Error:
            return self.send_json(503, {'error': 'not saved', **more})
        self.send_json(200, {'ok': True, **more})

    def log_message(self, *args):
        pass  # no visitor addresses in the logs


def prepare():
    database('''create table if not exists messages (
        id bigint generated always as identity primary key, at timestamptz not null default now(),
        session text not null, language text not null, text text not null, intent text not null,
        score real, guess text, line_id text not null, reply text not null, good boolean)''')
    # share is true only when the player agreed to have the message published.
    database('''alter table messages add column if not exists share boolean not null default false,
        add column if not exists version text, add column if not exists source text, add column if not exists reason text,
        add column if not exists meant text''')


if __name__ == '__main__':
    try:
        prepare()
    except psycopg.Error as e:  # people can still talk to her, and the page says that nothing is saved
        print('could not prepare the database:', type(e).__name__, file=sys.stderr, flush=True)
    ThreadingHTTPServer(('0.0.0.0', int(os.environ.get('PORT', 8000))), Handler).serve_forever()
