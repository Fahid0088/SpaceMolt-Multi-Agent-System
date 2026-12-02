"""Durable memory shared by all processes (SQLite, WAL).

tasks     - every A2A task: who delegated it, to which role/pilot, params, status, result
steps     - every non-repeatable MCP mutation inside a task (sent -> ok/error). A restarted
            worker reads this before acting, so a sale/buy/accept is never sent twice.
facts     - durable observations (belt deposits, explored systems, team counters)
missions  - completed mission ids per pilot (never completed twice)
llm_calls - every LLM request with provider, model and token usage (budget ledger)
sessions  - assessed run start/stop times (8 hour cap)
"""
import json
import sqlite3
import time
from contextlib import contextmanager
from pathlib import Path


class Store:
    def __init__(self, data_dir):
        self.path = Path(data_dir) / 'mas_state.sqlite3'
        with self.db() as db:
            db.execute('PRAGMA journal_mode=WAL')
            db.executescript('''
            CREATE TABLE IF NOT EXISTS tasks(task_id TEXT PRIMARY KEY, pilot TEXT, role TEXT, kind TEXT,
                params TEXT, rationale TEXT, delegated_by TEXT, status TEXT, created REAL, updated REAL, result TEXT);
            CREATE TABLE IF NOT EXISTS steps(task_id TEXT, step TEXT, status TEXT, args TEXT, response TEXT,
                updated REAL, PRIMARY KEY(task_id, step));
            CREATE TABLE IF NOT EXISTS facts(key TEXT PRIMARY KEY, value TEXT, updated REAL);
            CREATE TABLE IF NOT EXISTS missions(pilot TEXT, mission_id TEXT, completed REAL, response TEXT,
                PRIMARY KEY(pilot, mission_id));
            CREATE TABLE IF NOT EXISTS llm_calls(id INTEGER PRIMARY KEY, time REAL, provider TEXT, model TEXT,
                purpose TEXT, input_tokens INTEGER, output_tokens INTEGER, ok INTEGER, error TEXT);
            CREATE TABLE IF NOT EXISTS sessions(id INTEGER PRIMARY KEY, started REAL, ended REAL);
            ''')

    @contextmanager
    def db(self):
        con = sqlite3.connect(self.path, timeout=30)
        con.row_factory = sqlite3.Row
        try:
            yield con
            con.commit()
        finally:
            con.close()

    # ---------------- tasks ----------------
    def task(self, task_id):
        with self.db() as db:
            row = db.execute('SELECT * FROM tasks WHERE task_id=?', (task_id,)).fetchone()
        if not row:
            return None
        out = dict(row)
        out['params'] = json.loads(out['params'] or '{}')
        out['result'] = json.loads(out['result']) if out['result'] else None
        return out

    def create_task(self, task_id, pilot, role, kind, params, rationale, delegated_by='coordinator'):
        now = time.time()
        with self.db() as db:
            db.execute('INSERT OR IGNORE INTO tasks VALUES(?,?,?,?,?,?,?,?,?,?,?)',
                       (task_id, pilot, role, kind, json.dumps(params), rationale, delegated_by,
                        'dispatched', now, now, None))

    def set_task(self, task_id, status, result=None):
        with self.db() as db:
            db.execute('UPDATE tasks SET status=?, updated=?, result=COALESCE(?, result) WHERE task_id=?',
                       (status, time.time(), json.dumps(result, default=str) if result is not None else None, task_id))

    def open_tasks(self):
        with self.db() as db:
            rows = db.execute("SELECT task_id FROM tasks WHERE status IN ('dispatched','running') ORDER BY created").fetchall()
        return [self.task(r['task_id']) for r in rows]

    def recent_tasks(self, pilot, n=6):
        with self.db() as db:
            rows = db.execute('SELECT task_id,kind,status,params,result FROM tasks WHERE pilot=? ORDER BY created DESC LIMIT ?',
                              (pilot, n)).fetchall()
        out = []
        for r in rows:
            res = json.loads(r['result']) if r['result'] else {}
            out.append({'kind': r['kind'], 'status': r['status'], 'params': json.loads(r['params'] or '{}'),
                        'summary': (res or {}).get('summary'), 'error': (res or {}).get('error')})
        return out

    # ---------------- idempotent steps ----------------
    def step(self, task_id, step):
        with self.db() as db:
            row = db.execute('SELECT * FROM steps WHERE task_id=? AND step=?', (task_id, step)).fetchone()
        return dict(row) if row else None

    def mark_step(self, task_id, step, status, args=None, response=None):
        with self.db() as db:
            db.execute('INSERT INTO steps VALUES(?,?,?,?,?,?) ON CONFLICT(task_id,step) DO UPDATE SET '
                       'status=excluded.status, response=COALESCE(excluded.response, steps.response), updated=excluded.updated',
                       (task_id, step, status, json.dumps(args, default=str),
                        json.dumps(response, default=str)[:20000] if response is not None else None, time.time()))

    # ---------------- facts ----------------
    def fact(self, key, default=None):
        with self.db() as db:
            row = db.execute('SELECT value FROM facts WHERE key=?', (key,)).fetchone()
        return json.loads(row['value']) if row else default

    def set_fact(self, key, value):
        with self.db() as db:
            db.execute('INSERT INTO facts VALUES(?,?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value, updated=excluded.updated',
                       (key, json.dumps(value, default=str), time.time()))

    def add_to_fact(self, key, amount):
        with self.db() as db:
            db.execute('BEGIN IMMEDIATE')
            row = db.execute('SELECT value FROM facts WHERE key=?', (key,)).fetchone()
            value = (json.loads(row['value']) if row else 0) + amount
            db.execute('INSERT INTO facts VALUES(?,?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value, updated=excluded.updated',
                       (key, json.dumps(value), time.time()))
        return value

    def facts_like(self, prefix):
        with self.db() as db:
            rows = db.execute('SELECT key,value FROM facts WHERE key LIKE ?', (prefix + '%',)).fetchall()
        return {r['key']: json.loads(r['value']) for r in rows}

    # ---------------- missions ----------------
    def mission_done(self, pilot, mission_id):
        with self.db() as db:
            return db.execute('SELECT 1 FROM missions WHERE pilot=? AND mission_id=?', (pilot, mission_id)).fetchone() is not None

    def record_mission(self, pilot, mission_id, response):
        with self.db() as db:
            db.execute('INSERT OR IGNORE INTO missions VALUES(?,?,?,?)',
                       (pilot, mission_id, time.time(), json.dumps(response, default=str)[:5000]))

    def missions_completed(self, pilot=None):
        with self.db() as db:
            q = 'SELECT pilot, mission_id FROM missions' + (' WHERE pilot=?' if pilot else '')
            rows = db.execute(q, (pilot,) if pilot else ()).fetchall()
        return [dict(r) for r in rows]

    # ---------------- LLM ledger ----------------
    def llm_usage(self):
        with self.db() as db:
            row = db.execute('SELECT COUNT(*) n, COALESCE(SUM(input_tokens),0) i, COALESCE(SUM(output_tokens),0) o FROM llm_calls').fetchone()
            recent = db.execute('SELECT time FROM llm_calls WHERE time>? ORDER BY time', (time.time() - 60,)).fetchall()
        return {'requests': row['n'], 'input_tokens': row['i'], 'output_tokens': row['o'],
                'recent_times': [r['time'] for r in recent]}

    def record_llm(self, provider, model, purpose, input_tokens, output_tokens, ok, error=None):
        with self.db() as db:
            db.execute('INSERT INTO llm_calls VALUES(NULL,?,?,?,?,?,?,?,?)',
                       (time.time(), provider, model, purpose, input_tokens, output_tokens, int(ok), error))

    def llm_by_provider(self):
        with self.db() as db:
            rows = db.execute('SELECT provider, model, COUNT(*) n, SUM(ok) ok, COALESCE(SUM(input_tokens),0) i, '
                              'COALESCE(SUM(output_tokens),0) o FROM llm_calls GROUP BY provider, model').fetchall()
        return [dict(r) for r in rows]

    # ---------------- sessions ----------------
    def start_session(self):
        with self.db() as db:
            return db.execute('INSERT INTO sessions VALUES(NULL,?,NULL)', (time.time(),)).lastrowid

    def end_session(self, sid):
        with self.db() as db:
            db.execute('UPDATE sessions SET ended=? WHERE id=?', (time.time(), sid))

    def close_orphan_sessions(self):
        """A force-stopped run never writes its stop time. Close it at its last recorded
        activity (task update or LLM call) before the next session started."""
        with self.db() as db:
            rows = db.execute('SELECT id, started FROM sessions WHERE ended IS NULL ORDER BY started').fetchall()
            for r in rows:
                nxt = db.execute('SELECT MIN(started) FROM sessions WHERE started > ?', (r['started'],)).fetchone()[0] or time.time()
                last = db.execute('SELECT MAX(t) FROM (SELECT updated t FROM tasks WHERE updated BETWEEN ? AND ? '
                                  'UNION ALL SELECT time t FROM llm_calls WHERE time BETWEEN ? AND ?)',
                                  (r['started'], nxt, r['started'], nxt)).fetchone()[0]
                db.execute('UPDATE sessions SET ended=? WHERE id=?', (last or r['started'], r['id']))
        return len(rows)

    def runtime_seconds(self):
        with self.db() as db:
            return db.execute('SELECT COALESCE(SUM(COALESCE(ended,?)-started),0) FROM sessions', (time.time(),)).fetchone()[0]
