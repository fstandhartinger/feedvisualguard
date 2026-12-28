"""Small storage layer: Postgres in production, SQLite in tests."""
import os, sqlite3, threading
from contextlib import contextmanager
URL = os.getenv('DATABASE_URL', 'sqlite:///tmp/fvg.db')
PG = URL.startswith('postgres')
_pool = None; _lock = threading.RLock()
SCHEMA = '''
CREATE TABLE IF NOT EXISTS accounts(id TEXT PRIMARY KEY,email TEXT UNIQUE NOT NULL,plan TEXT NOT NULL DEFAULT '',status TEXT NOT NULL DEFAULT '',customer TEXT,subscription TEXT,lang TEXT NOT NULL DEFAULT 'en',period_start DOUBLE PRECISION NOT NULL DEFAULT 0,used INTEGER NOT NULL DEFAULT 0,created DOUBLE PRECISION NOT NULL,ended DOUBLE PRECISION,internal INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS feeds(id TEXT PRIMARY KEY,account_id TEXT NOT NULL,url TEXT NOT NULL,name TEXT NOT NULL,every TEXT NOT NULL DEFAULT 'daily',state TEXT NOT NULL DEFAULT 'queued',error TEXT NOT NULL DEFAULT '',total INTEGER NOT NULL DEFAULT 0,done INTEGER NOT NULL DEFAULT 0,last_run DOUBLE PRECISION NOT NULL DEFAULT 0,next_run DOUBLE PRECISION NOT NULL DEFAULT 0,created DOUBLE PRECISION NOT NULL);
CREATE TABLE IF NOT EXISTS items(feed_id TEXT NOT NULL,item_id TEXT NOT NULL,title TEXT NOT NULL,image TEXT NOT NULL,link TEXT NOT NULL,sig TEXT NOT NULL,verdict TEXT NOT NULL,result TEXT NOT NULL,seen DOUBLE PRECISION NOT NULL,checked DOUBLE PRECISION NOT NULL,tag TEXT NOT NULL DEFAULT '',hash TEXT NOT NULL DEFAULT '',PRIMARY KEY(feed_id,item_id));
CREATE TABLE IF NOT EXISTS tokens(hash TEXT PRIMARY KEY,account_id TEXT NOT NULL,kind TEXT NOT NULL,expires DOUBLE PRECISION NOT NULL);
CREATE TABLE IF NOT EXISTS events(id TEXT PRIMARY KEY,at DOUBLE PRECISION NOT NULL);
CREATE TABLE IF NOT EXISTS funnel(day TEXT NOT NULL,event TEXT NOT NULL,page TEXT NOT NULL,ref TEXT NOT NULL,n INTEGER NOT NULL,PRIMARY KEY(day,event,page,ref));
CREATE INDEX IF NOT EXISTS items_v ON items(feed_id,verdict);
CREATE INDEX IF NOT EXISTS feeds_a ON feeds(account_id)
'''

def init():
    global _pool
    if PG:
        from psycopg_pool import ConnectionPool
        from psycopg.rows import dict_row
        _pool = ConnectionPool(URL, min_size=1, max_size=6, kwargs={'prepare_threshold': None, 'row_factory': dict_row}, open=True)
    with tx() as q:
        for s in SCHEMA.split(';'):
            if s.strip(): q(s)
        if PG:
            for col in ('tag', 'hash'): q(f"ALTER TABLE items ADD COLUMN IF NOT EXISTS {col} TEXT NOT NULL DEFAULT ''")

@contextmanager
def tx():
    if PG:
        with _pool.connection() as c:
            yield lambda sql, *a: _rows(c.execute(sql.replace('?', '%s'), a))
    else:
        with _lock:
            c = sqlite3.connect(URL.removeprefix('sqlite://')); c.row_factory = sqlite3.Row
            try:
                yield lambda sql, *a: _rows(c.execute(sql, a)); c.commit()
            finally: c.close()

def _rows(cur):
    return Rows([dict(r) for r in cur.fetchall()] if cur.description else [], cur.rowcount)

class Rows(list):
    def __init__(s, rows, n): super().__init__(rows); s.count = n
    @property
    def one(s): return s[0] if s else None

def q(sql, *a):
    with tx() as t: return t(sql, *a)
