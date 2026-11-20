"""Single-process deterministic baseline. No LLM or A2A, same safety/memory."""
import argparse
import asyncio
import uuid

from enterprise.agents import Engine
from enterprise.config import load
from enterprise.limits import coordinator_lock


async def run(config, cycles):
    if config['mode'] != 'practice':
        raise ValueError('Use separate practice pilots and directory for baseline measurements')
    if cycles < 1:
        raise ValueError('cycles must be positive')
    for _ in range(min(cycles, config['safety']['max_actions'])):
        candidates = []
        for pilot in config['pilots']:
            for role in ('mining', 'trading'):
                engine = Engine(config, pilot['username'], role)
                result = await engine.handle({'task_id': str(uuid.uuid4()), 'pilot': pilot['username'], 'kind': 'assess'})
                if result['status'] != 'assessed':
                    raise RuntimeError('Baseline assessment failed; inspect local events')
                for index, proposal in enumerate(result['proposals']):
                    candidates.append((proposal['priority'], engine, result, index))
        if not candidates:
            raise RuntimeError('No safe deterministic candidate')
        _, engine, assessment, index = max(candidates, key=lambda x: x[0])
        result = await engine.handle({'task_id': str(uuid.uuid4()), 'pilot': engine.pilot, 'kind': 'execute',
                                      'assessment_id': assessment['task_id'], 'proposal_index': index,
                                      'rationale': 'Deterministic highest-priority role proposal'})
        if result['status'] in ('uncertain', 'rejected'):
            raise RuntimeError('Baseline stopped after failed action; inspect and reconcile')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config', required=True)
    parser.add_argument('--cycles', type=int, default=1)
    args = parser.parse_args()
    config = load(args.config)
    with coordinator_lock(config['data_dir']):
        asyncio.run(run(config, args.cycles))


if __name__ == '__main__':
    main()
