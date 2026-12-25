"""python tests.py, with DATABASE_URL pointing to an empty test database. Its messages are erased."""
import http.client
import json
import os
import tempfile
import threading
import unittest

import psycopg

import backup
import server
from lume_conversation import Conversation

SESSION, OTHER = 'a' * 32, 'b' * 32


def rows():
    with psycopg.connect(os.environ['DATABASE_URL']) as db:
        return db.execute('select text, good, reason, source, share, session, meant from messages order by id').fetchall()


class Privacy(unittest.TestCase):
    def test_names_are_erased(self):
        for text, saved in (
                ('a Beltrana Souza é minha chefe', 'a [private] é minha chefe'),
                ('o João da Silva me deve dinheiro', 'o [private] me deve dinheiro'),
                ('trabalho na Empresa Ficticia', 'trabalho na [private]'),
                ('estudo no Colégio Santo Fulano', 'estudo no [private]'),
                ('My boss Karen Miller yelled at me', 'My boss [private] yelled at me'),
                ("i'm Kate", "i'm [private]"),
                ('meu insta é @fulano_inventado', 'meu insta é [private]'),
                ('manda para ana@example.com', 'manda para [email]'),
                ('meu chefe se chama joão da silva', 'meu chefe se chama [private]'),
                ('my boss is named karen miller and she sucks', 'my boss is named [private] and she sucks'),
                ('I play Elden Ring with Karen', 'I play Elden Ring with [private]'),
                ('jogo com o Beltrano', 'jogo com o [private]'),
                ('Maria me ligou', '[private] me ligou'),
                ('karen is my boss', '[private] is my boss'),
                ('falei com a mariana ontem', 'falei com a [private] ontem'),
                ('ana kkkkk', '[private] kkkkk'),
                ('Ana e Beatriz brigaram', '[private] e [private] brigaram'),
                ('gosto de Beltrana Souza', 'gosto de [private]'),
                ('Beltrana Souza me ignorou', '[private] me ignorou'),
                ('Falei do João da Silva ontem', 'Falei do [private] ontem'),
                ('Sou de Cidade Falsa', 'Sou de [private]')):
            self.assertEqual(server.private(text, []), saved)

    def test_a_name_she_knows_goes_with_its_surname(self):
        self.assertEqual(server.private('meu amigo Fulano Inventado me ignorou', ['Fulano']), 'meu amigo [private] me ignorou')

    def test_games_bands_and_shows_stay(self):
        for text in ('gosto de Radiohead', 'curto muito Arctic Monkeys', 'ouço muito Linkin Park', 'I watch Jessica Jones', 'jogo Alan Wake e Max Payne', 'eu jogo Sekiro', 'I watch Bojack Horseman', 'Gosto de Radiohead e Pink Floyd', 'minha banda favorita é Linkin Park',
                     'o jogo se chama Hollow Knight', 'the game is called Hollow Knight', 'assisti Breaking Bad ontem', "I'm listening to Daft Punk"):
            self.assertEqual(server.private(text, []), text)

    def test_common_words_stay(self):
        for text in ('ave maria', 'moro em são paulo', 'o Kevin é a bolinha', 'will you help me', "i'm Lume", 'fala francês?',
                     'i am Brazilian', "I'm American", 'Oi Lume, tudo bem?', 'ai Meu Deus', 'Tendi nada', 'moro no Brasil', 'I love Christmas',
                     'MEU DEUS QUE SACO', 'o ChatGPT é melhor que você', "I'm so tired. I Love You", 'jogo Minecraft', "I'M SO TIRED", 'como você se chama?', 'ela se chama assim mesmo',
                     'my name is not important', 'o nome dele é muito feio', 'Meu Deus do Céu', 'sou do Brasil'):
            self.assertEqual(server.private(text, []), text)


class Talk(unittest.TestCase):
    def topic(self, text, portuguese):
        talk = Conversation(server.brain)
        talk.open(portuguese)
        return talk.reply(text, portuguese)[0]['intent']

    def test_danger_always_gets_help(self):
        for text, portuguese in (('i want to kill myself', False), ('eu quero me matar', True), ('não aguento mais viver desse jeito', True), ('my brother killed himself', False)):
            self.assertEqual(self.topic(text, portuguese), 'Crisis', text)

    def test_no_joke_when_someone_died(self):
        for text, portuguese in (('my grandma died yesterday', False), ('minha avó morreu ontem', True)):
            self.assertEqual(self.topic(text, portuguese), 'Sadness', text)

    def test_a_correction_replaces_the_old_taste(self):
        talk = Conversation(server.brain)
        talk.open(True)
        for text in ('gosto de pizza', 'na verdade não gosto de pizza não'):
            talk.reply(text, True)
        self.assertEqual(talk.reply('do que eu gosto?', True)[0]['intent'], 'AskedNothing')


class Site(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        server.prepare()
        cls.http = server.ThreadingHTTPServer(('127.0.0.1', 0), server.Handler)
        threading.Thread(target=cls.http.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.http.shutdown()
        cls.http.server_close()

    def setUp(self):
        server.database('truncate messages')
        server.visits.update({method: (0, {}) for method in server.LIMITS})
        self.url = os.environ['DATABASE_URL']

    def tearDown(self):
        os.environ['DATABASE_URL'] = self.url

    def ask(self, method, path, data=None):
        c = http.client.HTTPConnection(*self.http.server_address)
        c.request(method, path, data and json.dumps(data), {'Content-Type': 'application/json'})
        r = c.getresponse()
        body = r.read()
        c.close()
        return r.status, json.loads(body)

    def say(self, text, session=SESSION, **more):
        return self.ask('POST', '/api/message', {'session': session, 'language': 'en', 'text': text, **more})[1]

    def test_message_rating_and_reason(self):
        said = self.say('i like tea', source='reddit')
        self.assertTrue(said['saved'])
        rate = lambda **data: self.ask('POST', '/api/rating', {'session': SESSION, 'id': said['id'], **data})[0]
        self.assertEqual(rate(good=False, reason='topic'), 200)
        self.assertEqual(rows(), [('i like tea', False, 'topic', 'reddit', False, SESSION, None)])
        self.assertEqual(rate(good=True), 200)
        self.assertEqual(rows()[0][1:3], (True, None))
        self.assertEqual(rate(good=True, reason='topic'), 400)
        self.assertEqual(rate(good=False, reason='nonsense'), 400)

    def test_names_are_not_kept_in_a_real_conversation(self):
        for text in ('meu chefe se chama joão da silva', 'my name is john smith and i like tea', 'my cat is called Luna Costa', 'joão da silva me ligou'):
            self.say(text, language='pt' if 'joão' in text else 'en')
        self.assertEqual([r[0] for r in rows()], [
            'meu chefe se chama [private]', 'my name is [private] and i like tea', 'my cat is called [private]', '[private] me ligou'])

    def test_names_are_not_kept_in_her_answers(self):
        said = [self.say(text, language='pt')['text'] for text in ('gosto de Beltrana Souza', 'do que eu gosto?', 'o que eu te contei?', 'beltrana me ignorou')]
        self.assertIn('beltrana', ' '.join(said).lower())  # the player still sees the name
        saved = server.database('select text, reply from messages').fetchall()
        self.assertEqual(len(saved), 4)
        self.assertNotRegex(str(saved).lower(), 'beltrana|souza')

    def test_what_the_player_meant(self):
        self.say('my friend is called Bruno')
        wrong = self.say('that was sick')['id']
        rate = lambda **data: self.ask('POST', '/api/rating', {'session': SESSION, 'id': wrong, **data})
        meant = lambda text, session=SESSION: self.ask('POST', '/api/meant', {'session': session, 'id': wrong, 'language': 'en', 'text': text})
        rate(good=False, reason='topic')
        self.assertEqual(meant('i meant that bruno did something cool'), (200, {'ok': True, 'help': None}))
        self.assertEqual(rows()[1][6], 'i meant that [private] did something cool')
        meant('not mine', OTHER)
        self.assertEqual(rows()[1][6], 'i meant that [private] did something cool')
        self.assertIn('988', meant('i want to kill myself')[1]['help'])
        self.assertEqual(rows()[1][6], '[not saved]')
        self.assertEqual(meant('  ')[0], 400)
        rate(good=True)
        self.assertIsNone(rows()[1][6])

    def test_danger_is_not_kept(self):
        self.assertIsNone(self.say('i want to kill myself')['id'])
        self.assertEqual(rows()[0][0], '[not saved]')

    def test_the_demo_of_pocket_npc(self):
        say = lambda text, **more: self.ask('POST', '/api/demo', {'session': SESSION, 'language': 'en', 'text': text, 'character': 'Mira', 'topic': 'Hello', 'score': 0.5, **more})[0]
        self.assertEqual([say('Hi Mira, is Pip yours?'), say('Karen is my boss'), say('i want to kill myself')], [200] * 3)
        self.assertEqual([r[0] for r in rows()], ['Hi mira, is pip yours?', '[private] is my boss'])
        self.assertEqual(server.database('select distinct source, line_id, intent, share from messages').fetchall(), [('pocket-npc', 'Mira', 'Hello', False)])
        self.assertEqual([say('hi', character='Lume'), say('hi', topic='a b'), say('hi', score=2), say('hi', score=float('nan')), say(' ')], [400] * 5)

    def test_only_the_demo_may_send_from_another_site(self):
        for path, origin, allowed in (('/api/demo', server.DEMO, server.DEMO), ('/api/delete', server.DEMO, server.DEMO),
                                      ('/api/demo', 'https://example.com', None), ('/api/message', server.DEMO, None)):
            c = http.client.HTTPConnection(*self.http.server_address)
            c.request('OPTIONS', path, headers={'Origin': origin})
            self.assertEqual(c.getresponse().getheader('Access-Control-Allow-Origin'), allowed, path)
            c.close()

    def test_delete_only_reaches_your_own(self):
        self.say('hi')
        self.say('hello', OTHER)
        self.assertEqual(self.ask('POST', '/api/delete', {'session': SESSION})[0], 200)
        self.assertEqual([r[5] for r in rows()], [OTHER])

    def test_without_the_database_she_still_answers_and_says_it_was_not_saved(self):
        os.environ['DATABASE_URL'] = 'postgresql://nobody@127.0.0.1:1/none'
        said = self.say('hi')
        self.assertTrue(said['text'])
        self.assertFalse(said['saved'])
        self.assertEqual(self.ask('GET', '/healthz')[0], 200)
        self.assertEqual(self.ask('GET', '/healthz/database')[0], 503)
        os.environ['DATABASE_URL'] = self.url
        self.assertEqual(self.ask('GET', '/healthz/database')[0], 200)

    def test_backup(self):
        self.say('não é "fácil"\tnão 😀', source='reddit', share=True)
        self.say('hello', OTHER)
        before = rows()
        with tempfile.TemporaryDirectory() as folder:
            self.assertEqual(backup.save(folder + '/copy.jsonl'), 2)
            with self.assertRaises(SystemExit):  # never over other messages
                backup.restore(folder + '/copy.jsonl')
            server.database('drop table messages')
            self.assertEqual(backup.restore(folder + '/copy.jsonl'), 2)
        self.assertEqual(rows(), before)
        self.assertTrue(self.say('one more')['saved'])


if __name__ == '__main__':
    unittest.main()
