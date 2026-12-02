"""Single entry point for the final SpaceMolt multi-agent system.

  python run_mas.py run                 start mining agent + trading agent (2 processes) and the coordinator
  python run_mas.py worker --role mining     start ONE worker process (for restart demos)
  python run_mas.py worker --role trading
  python run_mas.py coordinator         start only the coordinator (workers already running)
  python run_mas.py status              team progress, LLM budget, tasks (no game calls, no LLM calls)
  python run_mas.py providers           list LLM providers from llm_providers.json (no calls)
"""
import argparse
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))


def cmd_run(args):
    procs = []
    try:
        for role in ('mining', 'trading'):
            cmd = [sys.executable, str(ROOT / 'run_mas.py'), 'worker', '--role', role]
            if args.config:
                cmd += ['--config', args.config]
            procs.append(subprocess.Popen(cmd, cwd=ROOT))
        time.sleep(3)
        from mas.coordinator import main
        main(args.config)
    finally:
        for p in procs:
            p.terminate()
        for p in procs:
            try:
                p.wait(10)
            except Exception:
                p.kill()


def cmd_status(args):
    import json
    from mas import load_config
    from mas.coordinator import team_progress
    from mas.store import Store
    config = load_config(args.config)
    store = Store(config['data_dir'])
    prog = team_progress(store, config['pilots'])
    print(json.dumps(prog, indent=2))
    u = store.llm_usage()
    prior = config.get('prior_assessed_usage', {})
    print(f"\nLLM requests: {u['requests']} this ledger + {prior.get('requests', 0)} prior = {u['requests'] + prior.get('requests', 0)} / 300")
    print(f"LLM tokens:   in {u['input_tokens']} out {u['output_tokens']} + prior {prior.get('tokens', 0)} = "
          f"{u['input_tokens'] + u['output_tokens'] + prior.get('tokens', 0)} / 250000")
    for row in store.llm_by_provider():
        print(f"   {row['provider']:<16} {row['model']:<24} requests={row['n']} ok={row['ok']} in={row['i']} out={row['o']}")
    print(f"Assessed runtime: {store.runtime_seconds()/60:.1f} min / 480 min")
    with store.db() as db:
        rows = db.execute('SELECT pilot, kind, status, COUNT(*) n FROM tasks GROUP BY pilot, kind, status ORDER BY pilot').fetchall()
    print('\nTasks:')
    for r in rows:
        print(f"   {r['pilot']:<16} {r['kind']:<18} {r['status']:<10} {r['n']}")
    for p in config['pilots']:
        print(f'Public profile: https://spacemolt.com/player/{p}')


def cmd_providers(args):
    from mas.llm import load_providers
    for p in load_providers():
        print(f"{p['name']:<18} {p['type']:<7} {p['model']}")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('command', nargs='?', default='run', choices=['run', 'worker', 'coordinator', 'status', 'providers'])
    ap.add_argument('--role', choices=['mining', 'trading'])
    ap.add_argument('--config')
    args = ap.parse_args()
    if args.command == 'run':
        cmd_run(args)
    elif args.command == 'worker':
        if not args.role:
            ap.error('--role is required for worker')
        from mas.worker import main as worker_main
        worker_main(args.role, args.config)
    elif args.command == 'coordinator':
        from mas.coordinator import main as coord_main
        coord_main(args.config)
    elif args.command == 'status':
        cmd_status(args)
    else:
        cmd_providers(args)


if __name__ == '__main__':
    main()
