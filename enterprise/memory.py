"""Transactional application task IDs survive A2A transport/process restarts.

Never expire a mutation lock automatically: an interrupted network call may have
committed on the game server. An operator must reconcile its outcome first.
"""
from __future__ import annotations

import hashlib
import json
import sqlite3
import time
from contextlib import contextmanager
from pathlib import Path

from scripts.evidence import scrub


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), allow_nan=False)


class Memory:
    def __init__(self, directory):
        self.directory = Path(directory)
        self.directory.mkdir(parents=True, exist_ok=True)
        self.path = self.directory / 'enterprise.sqlite3'
        with self.connect() as db:
            db.executescript('''
                CREATE TABLE IF NOT EXISTS jobs (
                    id TEXT PRIMARY KEY, fingerprint TEXT NOT NULL,
                    pilot TEXT NOT NULL, role TEXT NOT NULL, payload TEXT NOT NULL,
                    state TEXT NOT NULL, result TEXT, updated REAL NOT NULL);
                CREATE TABLE IF NOT EXISTS locks (pilot TEXT PRIMARY KEY, job TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS observations (
                    id INTEGER PRIMARY KEY, pilot TEXT, role TEXT, observed REAL, data TEXT);
                CREATE TABLE IF NOT EXISTS missions (
                    pilot TEXT, mission_id TEXT, result TEXT, PRIMARY KEY(pilot,mission_id));
                CREATE TABLE IF NOT EXISTS outbox (
                    id TEXT PRIMARY KEY, url TEXT NOT NULL, payload TEXT NOT NULL,
                    state TEXT NOT NULL, result TEXT);
            ''')

    @contextmanager
    def connect(self):
        db = sqlite3.connect(self.path, timeout=30)
        db.row_factory = sqlite3.Row
        try:
            yield db
            db.commit()
        except BaseException:
            db.rollback()
            raise
        finally:
            db.close()

    def claim(self, payload, role):
        identity = canonical({'role': role, 'payload': payload})
        fingerprint = hashlib.sha256(identity.encode()).hexdigest()
        with self.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            old = db.execute('SELECT * FROM jobs WHERE id=?', (payload['task_id'],)).fetchone()
            if old:
                if old['fingerprint'] != fingerprint:
                    raise ValueError('Task ID reused with different pilot, role or payload')
                if old['state'] == 'done':
                    return json.loads(old['result'])
                raise RuntimeError('Unresolved task: inspect state and reconcile; no automatic replay')
            if db.execute('SELECT 1 FROM locks WHERE pilot=?', (payload['pilot'],)).fetchone():
                raise RuntimeError('Pilot locked by an unfinished task; reconcile before continuing')
            db.execute('INSERT INTO jobs VALUES (?,?,?,?,?,?,?,?)',
                       (payload['task_id'], fingerprint, payload['pilot'], role,
                        canonical(payload), 'started', None, time.time()))
            db.execute('INSERT INTO locks VALUES (?,?)', (payload['pilot'], payload['task_id']))
        return None

    def finish(self, task_id, result, mission_id=None):
        with self.connect() as db:
            row = db.execute('SELECT pilot FROM jobs WHERE id=?', (task_id,)).fetchone()
            if not row:
                raise ValueError('Unknown task')
            clean = canonical(scrub(result))
            db.execute('UPDATE jobs SET state=?,result=?,updated=? WHERE id=?',
                       ('done', clean, time.time(), task_id))
            db.execute('DELETE FROM locks WHERE job=?', (task_id,))
            if mission_id:
                db.execute('INSERT OR REPLACE INTO missions VALUES (?,?,?)',
                           (row['pilot'], mission_id, clean))

    def fail(self, task_id, ambiguous, reason):
        with self.connect() as db:
            db.execute('UPDATE jobs SET state=?,result=?,updated=? WHERE id=? AND state="started"',
                       ('uncertain' if ambiguous else 'rejected', canonical({'error': reason}),
                        time.time(), task_id))
            if not ambiguous:
                db.execute('DELETE FROM locks WHERE job=?', (task_id,))

    def observe(self, pilot, role, data):
        with self.connect() as db:
            db.execute('INSERT INTO observations(pilot,role,observed,data) VALUES (?,?,?,?)',
                       (pilot, role, time.time(), canonical(scrub(data))))

    def history(self, limit=12):
        with self.connect() as db:
            return [dict(x) for x in db.execute(
                'SELECT id,pilot,role,state,result FROM jobs ORDER BY updated DESC LIMIT ?', (limit,))]

    def result(self, task_id, pilot, role):
        with self.connect() as db:
            row = db.execute('SELECT * FROM jobs WHERE id=? AND pilot=? AND role=? AND state="done"',
                             (task_id, pilot, role)).fetchone()
        if not row:
            raise ValueError('No completed assessment matching this pilot and role')
        return json.loads(row['result'])

    def mission_done(self, pilot, mission_id):
        with self.connect() as db:
            return bool(db.execute('SELECT 1 FROM missions WHERE pilot=? AND mission_id=?', (pilot, mission_id)).fetchone())

    def queue(self, url, payload):
        with self.connect() as db:
            db.execute('INSERT INTO outbox VALUES (?,?,?,?,NULL)',
                       (payload['task_id'], url, canonical(payload), 'pending'))

    def pending(self):
        with self.connect() as db:
            return [dict(x) for x in db.execute('SELECT * FROM outbox WHERE state="pending" ORDER BY rowid')]

    def acknowledge(self, task_id, result):
        with self.connect() as db:
            db.execute('UPDATE outbox SET state="received",result=? WHERE id=?',
                       (canonical(scrub(result)), task_id))

    def reconcile(self, task_id, outcome, evidence):
        if not evidence.strip():
            raise ValueError('Live evidence/reason is required')
        with self.connect() as db:
            row = db.execute('SELECT state FROM jobs WHERE id=?', (task_id,)).fetchone()
            if not row or row['state'] not in ('started', 'uncertain'):
                raise ValueError('Only interrupted/uncertain tasks can be reconciled')
            # This closes the old ID permanently. It never replays the action.
            db.execute('UPDATE jobs SET state=?,result=?,updated=? WHERE id=?',
                       ('reconciled_' + outcome, canonical({'evidence': evidence}), time.time(), task_id))
            db.execute('DELETE FROM locks WHERE job=?', (task_id,))
            db.execute('UPDATE outbox SET state="reconciled",result=? WHERE id=?',
                       (canonical({'outcome': outcome, 'evidence': evidence}), task_id))
