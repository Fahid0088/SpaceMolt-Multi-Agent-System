"""Build the final submission ZIP (source + docs + sanitized evidence). No secrets.

python -m scripts.package_final
-> ..\\SpaceMolt_Final_Submission.zip

llm_providers.json (may hold Groq keys) and the SQLite databases are never included;
llm_providers.example.json and an exported usage summary are included instead.
"""
import json
import sqlite3
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scripts.evidence import scrub  # noqa: E402

INCLUDE_DIRS = ['mas', 'enterprise', 'examples', 'docs']
INCLUDE_FILES = ['run_mas.py', 'baseline_single_agent.py', 'mas_config.json', 'llm_providers.example.json',
                 'requirements.txt', 'requirements.lock.txt', 'README.md', 'RUN_MAS.cmd', '.gitignore',
                 'scripts/__init__.py', 'scripts/evidence.py', 'scripts/package_final.py', 'scripts/platform_score.py']
NEVER = {'llm_providers.json'}


def usage_summary():
    db = sqlite3.connect(ROOT / 'runs/final/mas_state.sqlite3')
    db.row_factory = sqlite3.Row
    calls = [dict(r) for r in db.execute('SELECT provider, model, COUNT(*) requests, SUM(ok) ok, SUM(input_tokens) input_tokens, '
                                         'SUM(output_tokens) output_tokens FROM llm_calls GROUP BY provider, model')]
    sessions = [dict(r) for r in db.execute('SELECT id, started, ended FROM sessions')]
    tasks = [dict(r) for r in db.execute('SELECT pilot, role, kind, status, COUNT(*) n FROM tasks GROUP BY pilot, role, kind, status')]
    missions = [dict(r) for r in db.execute('SELECT pilot, mission_id, completed FROM missions')]
    stats = {r['key']: json.loads(r['value']) for r in db.execute("SELECT key, value FROM facts WHERE key LIKE 'stats:%'")}
    cfg = json.loads((ROOT / 'mas_config.json').read_text(encoding='utf-8'))
    return {'llm_calls_by_provider': calls, 'prior_assessed_usage': cfg.get('prior_assessed_usage'),
            'sessions': sessions, 'runtime_seconds': sum((s['ended'] or s['started']) - s['started'] for s in sessions),
            'tasks': tasks, 'missions_completed': missions, 'live_game_stats': stats}


def main():
    out = ROOT.parent / 'SpaceMolt_Final_Submission.zip'
    with zipfile.ZipFile(out, 'w', zipfile.ZIP_DEFLATED) as z:
        for d in INCLUDE_DIRS:
            for p in (ROOT / d).rglob('*'):
                if p.is_file() and '__pycache__' not in p.parts and p.name not in NEVER:
                    z.write(p, 'SpaceMolt_MAS/' + p.relative_to(ROOT).as_posix())
        for f in INCLUDE_FILES:
            if (ROOT / f).exists():
                z.write(ROOT / f, 'SpaceMolt_MAS/' + f)
        events = [json.dumps(scrub(json.loads(line)), ensure_ascii=False)
                  for line in (ROOT / 'runs/final/events.jsonl').read_text(encoding='utf-8').splitlines() if line.strip()]
        z.writestr('SpaceMolt_MAS/evidence/events.jsonl', '\n'.join(events) + '\n')
        z.writestr('SpaceMolt_MAS/evidence/usage_and_memory_summary.json', json.dumps(usage_summary(), indent=2, default=str))
        for p in sorted((ROOT / 'runs/final').glob('console_run*.txt')):
            z.writestr('SpaceMolt_MAS/evidence/console/' + p.name, scrub(p.read_text(encoding='utf-8', errors='replace')))
    print(out, round(out.stat().st_size / 1024), 'KB')


if __name__ == '__main__':
    main()
