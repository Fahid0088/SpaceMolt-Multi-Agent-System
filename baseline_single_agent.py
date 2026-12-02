"""Single-agent deterministic BASELINE (assignment requirement: baseline comparison).

Same game skills and safety checks as the MAS, but:
  * ONE process, ONE pilot, no A2A delegation, no LLM: the fixed rule policy
    (mas.coordinator.fallback_choice) picks every step.
  * Use it on a separate PRACTICE pilot so the assessed profiles are not inflated:
        python baseline_single_agent.py --pilot YOUR_PRACTICE_PILOT --decisions 12
  * --dry-run prints the decision the rule policy would take from a fresh observation
    without changing the game (safe on any pilot).

Results go to runs/baseline/ (events.jsonl + mas_state.sqlite3) for the report.
"""
import argparse
import asyncio
import sys
import time
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from mas import load_config                              # noqa: E402
from mas.coordinator import build_options, fallback_choice, team_progress, validate_choice  # noqa: E402
from mas.log import log, setup                           # noqa: E402
from mas.mcp_client import GameError, Pilot, Uncertain, configure_throttle  # noqa: E402
from mas.skills import SKILLS, Ctx, snapshot             # noqa: E402
from mas.store import Store                              # noqa: E402

ROLE_OF = {k: role for role, kinds in SKILLS.items() for k in kinds}


async def run(pilot, decisions, dry_run, data_dir):
    config = load_config()
    config['data_dir'] = data_dir
    Path(data_dir).mkdir(parents=True, exist_ok=True)
    setup(data_dir)
    configure_throttle(data_dir)
    store = Store(data_dir)
    limits = config['limits']
    started = time.time()
    sid = store.start_session()
    agent = f'baseline:{pilot}'
    try:
        async with Pilot(pilot, agent) as p:
            for n in range(1, decisions + 1):
                tid = str(uuid.uuid4())
                p.task_id = tid
                ctx = Ctx(p, store, tid, limits, agent)
                snap = await snapshot(ctx)
                history = [h for h in store.recent_tasks(pilot, 8) if h['kind'] != 'observe']
                opts = build_options(pilot, snap, store, limits, history)
                choice = fallback_choice(opts, limits)
                validate_choice(choice, opts, limits)
                log('baseline.decision', agent, tid, console=f'#{n} {choice["kind"]} {choice["params"]} | {choice["rationale"]}',
                    kind=choice['kind'], params=choice['params'], options=list(opts))
                if dry_run or choice['kind'] == 'finish':
                    break
                store.create_task(tid, pilot, ROLE_OF[choice['kind']], choice['kind'], choice['params'], choice['rationale'], 'baseline')
                try:
                    out = await SKILLS[ROLE_OF[choice['kind']]][choice['kind']](ctx, choice['params'])
                    store.set_task(tid, 'done', {'summary': out.get('summary')})
                    if choice['kind'] == 'market_buy':
                        store.set_fact(f'bought:{pilot}', True)
                    log('baseline.result', agent, tid, console=out.get('summary', '')[:200])
                except (GameError, Uncertain) as exc:
                    store.set_task(tid, 'failed', {'error': str(exc)})
                    log('baseline.failed', agent, tid, console=str(exc)[:200])
    finally:
        store.end_session(sid)
    prog = team_progress(store, [pilot, pilot + '-none'])
    log('baseline.summary', agent, console=f'{prog["per_pilot"][pilot]} in {(time.time()-started)/60:.1f} min, 0 LLM calls',
        progress=prog['per_pilot'][pilot], minutes=(time.time() - started) / 60)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--pilot', required=True)
    ap.add_argument('--decisions', type=int, default=12)
    ap.add_argument('--dry-run', action='store_true')
    ap.add_argument('--data-dir', default=str(Path(__file__).resolve().parent / 'runs' / 'baseline'))
    a = ap.parse_args()
    asyncio.run(run(a.pilot, a.decisions, a.dry_run, a.data_dir))


if __name__ == '__main__':
    main()
