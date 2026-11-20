"""CLI for real MCP gameplay, independent A2A workers and durable recovery."""
import argparse
import asyncio
import getpass
import json
import socket

import keyring

from enterprise.agents import serve, send_task
from enterprise.config import load
from enterprise.coordinator import run, event
from enterprise.limits import Limits, coordinator_lock
from enterprise.memory import Memory
from enterprise.game import Game


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='command', required=True)
    worker = commands.add_parser('worker')
    worker.add_argument('--config', required=True)
    worker.add_argument('--pilot', required=True)
    worker.add_argument('--role', required=True, choices=('mining', 'trading'))
    coord = commands.add_parser('coordinator')
    coord.add_argument('--config', required=True)
    coord.add_argument('--cycles', type=int, default=1)
    commands.add_parser('save-key')
    inspect = commands.add_parser('inspect')
    inspect.add_argument('--config', required=True)
    inspect.add_argument('--pilot', required=True)
    for name in ('status', 'stop-session', 'reconcile', 'replay'):
        p = commands.add_parser(name)
        p.add_argument('--config', required=True)
        if name in ('reconcile', 'replay'):
            p.add_argument('--task-id', required=True)
        if name == 'reconcile':
            p.add_argument('--outcome', required=True, choices=('applied', 'not_applied'))
            p.add_argument('--evidence', required=True, help='Reference to live state/receipt; never secrets')
    args = parser.parse_args()
    if args.command == 'save-key':
        key = getpass.getpass('Groq API key (hidden): ').strip()
        if not key:
            raise ValueError('Key cannot be empty')
        keyring.set_password('spacemolt-mas', 'groq-api-key', key)
        print('Saved in OS credential vault')
        return
    config = load(args.config)
    if args.command == 'worker':
        serve(config, args.pilot, args.role)
    elif args.command == 'coordinator':
        asyncio.run(run(config, args.cycles))
    elif args.command == 'status':
        print(json.dumps({'budget': Limits(config['data_dir']).summary(),
                          'recent_tasks': Memory(config['data_dir']).history(),
                          'pending_dispatches': len(Memory(config['data_dir']).pending())}, indent=2))
    elif args.command == 'stop-session':
        with coordinator_lock(config['data_dir']):
            Limits(config['data_dir']).stop()
            event(config, 'recovery.session_closed_by_operator')
    elif args.command == 'reconcile':
        with coordinator_lock(config['data_dir']):
            for pilot in config['pilots']:
                for url in pilot['workers'].values():
                    port=int(url.rsplit(':',1)[1])
                    with socket.socket() as connection:
                        if connection.connect_ex(('127.0.0.1',port)) == 0:
                            raise ValueError('Stop all workers before reconciliation; an action may still be in flight')
            Memory(config['data_dir']).reconcile(args.task_id, args.outcome, args.evidence)
            event(config, 'recovery.reconciled', args.task_id, outcome=args.outcome, evidence=args.evidence)
    elif args.command == 'inspect':
        if args.pilot not in {p['username'] for p in config['pilots']}:
            raise ValueError('Pilot must be configured')
        async def inspect_live():
            async with Game(args.pilot) as game:
                await game.login()
                data=await game.observe('trading')
                event(config,'recovery.live_inspection',pilot=args.pilot,observation=data)
                from scripts.evidence import scrub
                print(json.dumps(scrub(data),indent=2))
        asyncio.run(inspect_live())
    elif args.command == 'replay':
        with Memory(config['data_dir']).connect() as db:
            job = db.execute('SELECT * FROM jobs WHERE id=? AND state="done"', (args.task_id,)).fetchone()
        if not job:
            raise ValueError('Replay requires a completed task')
        url = next(p['workers'][job['role']] for p in config['pilots'] if p['username'] == job['pilot'])
        print(json.dumps(asyncio.run(send_task(url, json.loads(job['payload']))), indent=2))


if __name__ == '__main__':
    main()
