"""Subscription event journal and replayable projection in one transaction."""
import json
import sqlite3
import time
from pathlib import Path

DB = '/data/subscriptions.db'


def connect():
    db = sqlite3.connect(DB, timeout=15)
    db.row_factory = sqlite3.Row
    return db


def initialize():
    Path('/data').mkdir(exist_ok=True)
    with connect() as db:
        db.executescript('''
        PRAGMA journal_mode=WAL;
        CREATE TABLE IF NOT EXISTS events(
          seq INTEGER PRIMARY KEY AUTOINCREMENT, subscription_id TEXT NOT NULL,
          version INTEGER NOT NULL, kind TEXT NOT NULL, payload TEXT NOT NULL,
          created REAL NOT NULL, UNIQUE(subscription_id,version));
        CREATE TABLE IF NOT EXISTS subscriptions(id TEXT PRIMARY KEY, body TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS cycles(
          id TEXT PRIMARY KEY, subscription_id TEXT NOT NULL, cycle_number INTEGER NOT NULL,
          stage TEXT NOT NULL, attempts INTEGER NOT NULL DEFAULT 0, retry_at REAL NOT NULL DEFAULT 0,
          error TEXT, body TEXT NOT NULL, UNIQUE(subscription_id,cycle_number));
        ''')


def load(db, sid):
    row = db.execute('SELECT body FROM subscriptions WHERE id=?', (sid,)).fetchone()
    return json.loads(row['body']) if row else None


def append(db, sid, kind, patch):
    state = load(db, sid) or {'id': sid, 'version': 0}
    state.update(patch)
    state['version'] += 1
    db.execute('INSERT INTO events(subscription_id,version,kind,payload,created) VALUES(?,?,?,?,?)',
               (sid, state['version'], kind, json.dumps(patch), time.time()))
    db.execute('INSERT OR REPLACE INTO subscriptions VALUES(?,?)', (sid, json.dumps(state)))
    return state


def rebuild(db):
    states = {}
    for row in db.execute('SELECT * FROM events ORDER BY seq'):
        state = states.setdefault(row['subscription_id'], {'id': row['subscription_id']})
        state.update(json.loads(row['payload']))
        state['version'] = row['version']
    db.execute('DELETE FROM subscriptions')
    db.executemany('INSERT INTO subscriptions VALUES(?,?)', ((sid, json.dumps(s)) for sid, s in states.items()))
    return len(states)
