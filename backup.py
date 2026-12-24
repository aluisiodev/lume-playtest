"""Copies every message to a file, or puts a copy into an empty database.

python backup.py save exports/messages.jsonl
python backup.py restore exports/messages.jsonl

DATABASE_URL says which database. The copies are private: exports/ never goes to git.
"""
import json
import os
import sys

import psycopg
from psycopg import sql
from psycopg.rows import dict_row

import server


def save(path):
    with psycopg.connect(os.environ['DATABASE_URL']) as db:
        rows = db.cursor(row_factory=dict_row).execute('select * from messages order by id').fetchall()
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path + '.new', 'w', encoding='utf8') as f:  # an interrupted copy never replaces a good one
        f.writelines(json.dumps(row, ensure_ascii=False, default=str) + '\n' for row in rows)
    os.replace(path + '.new', path)
    return len(rows)


def restore(path):
    with open(path, encoding='utf8') as f:
        rows = [json.loads(line) for line in f]
    server.prepare()
    with psycopg.connect(os.environ['DATABASE_URL']) as db:
        if db.execute('select 1 from messages limit 1').fetchone():
            sys.exit('This database already has messages. Nothing was changed.')
        for row in rows:
            db.execute(sql.SQL('insert into messages ({}) overriding system value values ({})').format(
                sql.SQL(',').join(map(sql.Identifier, row)), sql.SQL(',').join(sql.Placeholder() * len(row))), list(row.values()))
        db.execute("select setval(pg_get_serial_sequence('messages', 'id'), (select coalesce(max(id), 0) + 1 from messages), false)")
    return len(rows)


if __name__ == '__main__':
    if len(sys.argv) != 3 or sys.argv[1] not in ('save', 'restore'):
        sys.exit(__doc__)
    print({'save': save, 'restore': restore}[sys.argv[1]](sys.argv[2]), 'messages')
