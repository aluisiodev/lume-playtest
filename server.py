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
from lume_privacy import mask, normal

HERE = os.path.dirname(os.path.abspath(__file__))
STATIC = HERE + '/static'
TYPES = {'html': 'text/html; charset=utf-8', 'png': 'image/png', 'woff2': 'font/woff2'}
MAX_BODY, MAX_TEXT, MAX_PLAYERS = 2000, 200, 2000
LIMITS = {'GET': (120, 600), 'POST': (30, 60)}  # requests per visitor, in how many seconds
SESSION = re.compile(r'[a-f0-9]{32}')
SOURCE = re.compile(r'[a-z0-9-]{1,20}')  # ?from=reddit in the link
VERSION = os.environ.get('RENDER_GIT_COMMIT', '')[:7] or None
CAPITAL = r"[A-ZÀ-Ý][\w'’]*[a-zà-ÿ]"  # not in capitals from end to end, which is only shouting
NAMES = re.compile(rf"\b{CAPITAL}(?:\s+(?:d[aeo]s?\s+)?{CAPITAL})*\b")
PEOPLES = set('brazilian american canadian british english irish scottish australian indian mexican german french italian spanish portuguese polish '
              'russian chinese japanese korean african european christian muslim jewish catholic buddhist'.split())  # "I'm Brazilian" has no name
SURNAMES = rf"(?:\s+(?:d[aeo]s?\s+)?{CAPITAL})*"
FULL_NAME = re.compile(rf"\b{CAPITAL}\s+d[aeo]s?\s+{CAPITAL}{SURNAMES}|(?<![\w@])@\w[\w.]{{2,}}")  # João da Silva, @someone
INTRODUCED = re.compile(rf"\b((?i:my name is|call me|i['’]?m|i am|meu nome é|me chamo|me chama de|(?:eu )?sou [oa]|aqui é [oa])\s+)({CAPITAL}){SURNAMES}")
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
with open(HERE + '/nlp/phrases/topics.tsv', encoding='utf8') as phrases:
    WORDS = {w for w in re.findall(r"[\w'’]+", phrases.read()) if w.islower()} | PEOPLES | {'lume'}
players = collections.OrderedDict()  # session -> Conversation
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
        talk = players.pop(session, None) or Conversation(brain)
        if talk.last is None:
            talk.open(language == 'pt')  # static/index.html shows the same line
        players[session] = talk
        while len(players) > MAX_PLAYERS:
            players.popitem(last=False)
        line, reply, reading = talk.reply(message, language == 'pt')
        return line, reply, reading, [talk.name, *talk.notes.personal()]


def unknown_name(m):
    """A word with a capital letter that is in none of her phrases is probably a name. The first word of a sentence always has a capital."""
    words = [w for w in re.findall(r"[\w'’]+", m[0]) if w[0].isupper()]
    if len(words) == 1 and re.search(r'(^|[.!?…:\n]\s*)$', m.string[:m.start()]):
        return m[0]
    return m[0] if all(w.lower() in WORDS for w in words) else '[private]'


def private(text, personal):
    """What may be saved. She remembers names and the player's town during the conversation, but the ones found here are not saved."""
    for word in filter(None, personal):
        text = re.sub(rf"\b(?i:{re.escape(word)})\b{SURNAMES}", '[private]', text)
    text = INTRODUCED.sub(lambda m: m[0] if m[2].lower() in PEOPLES else m[1] + '[private]', mask(text))
    return NAMES.sub(unknown_name, FULL_NAME.sub('[private]', text))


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
            elif self.path == '/api/rating':
                self.rating(data)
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
        line, reply, reading, personal = answer(data['session'], text, language)
        reading = reading or {}
        crisis = line['intent'] == 'Crisis'  # someone may be in danger: the words are not kept and no rating is asked
        text = '[not saved]' if crisis else private(text, personal)
        saved = None
        try:
            saved = database(
                'insert into messages (session, language, text, intent, score, guess, line_id, reply, share, version, source) values (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) returning id',
                (data['session'], language, text, line['intent'], reading.get('score'), reading.get('guess'), line['id'], private(reply, personal), share, VERSION, source)).fetchone()[0]
        except psycopg.Error as e:
            print('could not save:', type(e).__name__, file=sys.stderr, flush=True)
        self.send_json(200, {'id': None if crisis else saved, 'text': reply, 'expression': line['expression'], 'saved': saved is not None})

    def rating(self, data):
        if type(data['id']) is not int or type(data['good']) is not bool:
            raise ValueError
        reason = data.get('reason')
        if reason is not None and (data['good'] or reason not in REASONS):
            raise ValueError
        self.change('update messages set good = %s, reason = %s where id = %s and session = %s', (data['good'], reason, data['id'], data['session']))

    def change(self, sql, values=()):
        try:
            database(sql, values)
        except psycopg.Error:
            return self.send_json(503, {'error': 'not saved'})
        self.send_json(200, {'ok': True})

    def log_message(self, *args):
        pass  # no visitor addresses in the logs


def prepare():
    database('''create table if not exists messages (
        id bigint generated always as identity primary key, at timestamptz not null default now(),
        session text not null, language text not null, text text not null, intent text not null,
        score real, guess text, line_id text not null, reply text not null, good boolean)''')
    # share is true only when the player agreed to have the message published.
    database('''alter table messages add column if not exists share boolean not null default false,
        add column if not exists version text, add column if not exists source text, add column if not exists reason text''')


if __name__ == '__main__':
    try:
        prepare()
    except psycopg.Error as e:  # people can still talk to her, and the page says that nothing is saved
        print('could not prepare the database:', type(e).__name__, file=sys.stderr, flush=True)
    ThreadingHTTPServer(('0.0.0.0', int(os.environ.get('PORT', 8000))), Handler).serve_forever()
