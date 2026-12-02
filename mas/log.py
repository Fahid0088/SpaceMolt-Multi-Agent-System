"""Observability: every event goes to JSONL (sanitized) and a readable console line."""
import json
import sys
import threading
from datetime import datetime, timezone
from pathlib import Path

from scripts.evidence import scrub, remember_secret  # noqa: F401  (re-exported)

_lock = threading.Lock()
_path = None

COLORS = {'coordinator': '\033[96m', 'mining': '\033[93m', 'trading': '\033[92m', 'llm': '\033[95m'}
RESET = '\033[0m'


def setup(data_dir):
    global _path
    _path = Path(data_dir) / 'events.jsonl'
    _path.parent.mkdir(parents=True, exist_ok=True)


def short(value, n=160):
    text = value if isinstance(value, str) else json.dumps(value, default=str, ensure_ascii=False)
    text = text.replace('\n', ' | ')
    return text if len(text) <= n else text[:n] + '...'


def log(event, agent, task_id=None, console=None, **data):
    """event: dotted name, agent: who acted, task_id: A2A application task id."""
    now = datetime.now(timezone.utc)
    item = {'time_utc': now.isoformat(), 'event': event, 'agent': agent,
            'task_id': task_id, 'data': scrub(data)}
    with _lock:
        if _path is not None:
            with _path.open('a', encoding='utf-8') as f:
                f.write(json.dumps(item, ensure_ascii=False, default=str) + '\n')
    color = COLORS.get(agent.split(':')[0], '')
    line = console if console is not None else short(scrub(data))
    tid = ('[' + task_id[:8] + '] ') if task_id else ''
    try:
        print(f"{color}{now.astimezone():%H:%M:%S} {agent:<24} {event:<22}{RESET} {tid}{line}", flush=True)
    except UnicodeEncodeError:
        sys.stdout.buffer.write((f"{now:%H:%M:%S} {agent} {event} {tid}{line}\n").encode('ascii', 'replace'))
    return item
