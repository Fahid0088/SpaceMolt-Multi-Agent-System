"""Shared runtime and conservative LLM reservations across all group processes."""
import sqlite3
import time
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path


class LimitReached(RuntimeError):
    pass


class Limits:
    def __init__(self, directory):
        self.path = Path(directory) / 'limits.sqlite3'
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.connect() as db:
            db.executescript('''
                CREATE TABLE IF NOT EXISTS calls (
                    id INTEGER PRIMARY KEY, started REAL, model TEXT,
                    reserved INTEGER, input_tokens INTEGER, output_tokens INTEGER, state TEXT);
                CREATE TABLE IF NOT EXISTS sessions (
                    id INTEGER PRIMARY KEY, started REAL, ended REAL);
            ''')

    @contextmanager
    def connect(self):
        db = sqlite3.connect(self.path, timeout=30)
        try:
            yield db
            db.commit()
        except BaseException:
            db.rollback()
            raise
        finally:
            db.close()

    def summary(self):
        with self.connect() as db:
            calls = db.execute('SELECT COUNT(*),COALESCE(SUM(reserved),0),COALESCE(SUM(input_tokens),0),COALESCE(SUM(output_tokens),0) FROM calls').fetchone()
            seconds = db.execute('SELECT COALESCE(SUM(COALESCE(ended,?)-started),0) FROM sessions', (time.time(),)).fetchone()[0]
            uncertain = db.execute('SELECT COUNT(*) FROM calls WHERE state!="ok"').fetchone()[0]
        return {'requests': calls[0], 'charged_tokens': calls[1], 'known_input_tokens': calls[2],
                'known_output_tokens': calls[3], 'calls_with_unknown_usage': uncertain,
                'runtime_seconds': seconds}

    def reserve(self, model, token_bound):
        if token_bound < 1:
            raise ValueError('Positive conservative token reservation required')
        with self.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            count, tokens = db.execute('SELECT COUNT(*),COALESCE(SUM(reserved),0) FROM calls').fetchone()
            recent = db.execute('SELECT COUNT(*) FROM calls WHERE started>?', (time.time()-60,)).fetchone()[0]
            if count >= 300 or tokens + token_bound > 250000:
                raise LimitReached('Shared LLM request/token cap would be exceeded')
            if recent >= 2:
                raise LimitReached('Rolling two-request-per-minute limit; wait before planning')
            return db.execute('INSERT INTO calls VALUES(NULL,?,?,?,?,?,?)',
                              (time.time(), model, token_bound, None, None, 'reserved')).lastrowid

    def complete(self, ident, input_tokens, output_tokens):
        if min(input_tokens, output_tokens) < 0:
            raise ValueError('Invalid token usage')
        with self.connect() as db:
            db.execute("UPDATE calls SET reserved=?,input_tokens=?,output_tokens=?,state='ok' WHERE id=? AND state='reserved'",
                       (input_tokens+output_tokens, input_tokens, output_tokens, ident))

    def wait_seconds(self):
        with self.connect() as db:
            rows = db.execute('SELECT started FROM calls WHERE started>? ORDER BY started', (time.time()-60,)).fetchall()
        return max(0, rows[0][0]+60-time.time()+0.1) if len(rows) >= 2 else 0

    def start(self):
        with self.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            if db.execute('SELECT 1 FROM sessions WHERE ended IS NULL').fetchone():
                raise LimitReached('An assessed session is already open; inspect and stop it after a crash')
            used = db.execute('SELECT COALESCE(SUM(ended-started),0) FROM sessions').fetchone()[0]
            if used >= 28800:
                raise LimitReached('Eight aggregate assessed hours exhausted')
            first = db.execute('SELECT MIN(started) FROM sessions').fetchone()[0]
            # Seven consecutive calendar days in the course timezone.
            local = timezone(timedelta(hours=5))
            if first and (datetime.now(local).date() - datetime.fromtimestamp(first, local).date()).days >= 7:
                raise LimitReached('Seven-calendar-day assessed window has closed')
            return db.execute('INSERT INTO sessions VALUES(NULL,?,NULL)', (time.time(),)).lastrowid

    def stop(self, ident=None):
        with self.connect() as db:
            if ident is None:
                db.execute('UPDATE sessions SET ended=? WHERE ended IS NULL', (time.time(),))
            else:
                db.execute('UPDATE sessions SET ended=? WHERE id=? AND ended IS NULL', (time.time(), ident))

    def check_runtime(self, assessed):
        if not assessed:
            return
        with self.connect() as db:
            running = db.execute('SELECT 1 FROM sessions WHERE ended IS NULL').fetchone()
            first = db.execute('SELECT MIN(started) FROM sessions').fetchone()[0]
        if not running or self.summary()['runtime_seconds'] >= 28800:
            raise LimitReached('No active assessed session or eight-hour cap reached')
        local = timezone(timedelta(hours=5))
        if first and (datetime.now(local).date() - datetime.fromtimestamp(first, local).date()).days >= 7:
            raise LimitReached('Seven-calendar-day assessed window has closed')


@contextmanager
def coordinator_lock(directory):
    """OS releases the coordinator lock even if its process is killed."""
    path = Path(directory) / 'coordinator.lock'
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('a+b') as handle:
        handle.seek(0)
        if path.stat().st_size == 0:
            handle.write(b'0')
            handle.flush()
        handle.seek(0)
        try:
            if __import__('os').name == 'nt':
                import msvcrt
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            raise RuntimeError('Another coordinator/baseline owns this group directory') from exc
        try:
            yield
        finally:
            handle.seek(0)
            if __import__('os').name == 'nt':
                msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
