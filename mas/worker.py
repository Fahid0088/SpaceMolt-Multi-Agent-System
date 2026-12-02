"""Role worker agent (independent process, A2A server).

python run_mas.py worker --role mining     (port from mas_config.json)
python run_mas.py worker --role trading

One worker process serves its role for both pilots. It never decides WHAT to do; it
validates and executes the delegated task, then reports game-confirmed evidence.
Duplicate / re-sent task ids return the stored result or resume from the step ledger.
"""
import asyncio
import time

from mas import load_config
from mas.a2a_io import serve
from mas.log import log, setup
from mas.mcp_client import GameError, Pilot, Uncertain, configure_throttle
from mas.skills import SKILLS, Ctx
from mas.store import Store

DESCRIPTIONS = {
    'mining': {'mining_run': 'Undock, travel to an asteroid belt, mine until target/cargo full, return and dock',
               'observe': 'Fresh authenticated snapshot of ship, cargo, missions'},
    'trading': {'observe': 'Fresh snapshot incl. missions board and market', 'accept_missions': 'Accept mission ids',
                'complete_missions': 'Turn in finished missions', 'market_buy': 'Instant buy (price/spend guarded)',
                'sell_cargo': 'Instant sell into live exchange bids', 'explore_jump': 'Jump to adjacent system and dock',
                'refuel': 'Refuel at station', 'dock': 'Travel to the local station and dock',
                'buy_equipment': 'Buy and install one module', 'store_cargo': 'Move unsellable cargo to station storage'},
}


class RoleWorker:
    def __init__(self, config, role):
        self.config, self.role = config, role
        self.store = Store(config['data_dir'])
        self.agent = f'{role}-agent'
        self.running = {}                      # task_id -> asyncio.Task (same-process duplicates)
        self.pilot_locks = {p: asyncio.Lock() for p in config['pilots']}
        self.sessions = {}                     # pilot -> connected Pilot (reused across tasks)

    async def session(self, pilot, agent, tid):
        """One persistent authenticated MCP session per pilot in this process."""
        p = self.sessions.get(pilot)
        if p is None:
            p = Pilot(pilot, agent, tid)
            await p.connect()
            self.sessions[pilot] = p
        p.agent, p.task_id = agent, tid
        return p

    async def drop_session(self, pilot):
        p = self.sessions.pop(pilot, None)
        if p:
            await p.close()          # abandons (keeps referenced) rather than closing across tasks

    def received(self, job, transport_id):
        log('a2a.received', f'{self.agent}:{job.get("pilot")}', job.get('task_id'),
            console=f'task {job.get("kind")} from {job.get("delegated_by")} (A2A task {transport_id[:8]})',
            kind=job.get('kind'), params=job.get('params'), a2a_transport_task=transport_id)

    async def handle(self, job):
        tid, pilot, kind = job.get('task_id'), job.get('pilot'), job.get('kind')
        if pilot not in self.config['pilots'] or kind not in SKILLS[self.role] or not isinstance(tid, str):
            return {'task_id': tid, 'status': 'failed', 'error': f'{self.role} agent cannot run {kind} for {pilot}'}
        if tid in self.running:                                   # same task re-sent while running
            log('task.duplicate_wait', f'{self.agent}:{pilot}', tid, console='duplicate delivery; waiting for the running copy')
            return await asyncio.shield(self.running[tid])
        prior = self.store.task(tid)
        if prior and prior['status'] in ('done', 'failed') and prior['result']:
            log('task.duplicate_recovered', f'{self.agent}:{pilot}', tid, console='task already finished; returning stored result (no replay)')
            return prior['result']
        if prior and prior['status'] == 'running':
            log('recovery.resume', f'{self.agent}:{pilot}', tid, console='task was interrupted by a restart; resuming from step ledger')
        self.store.create_task(tid, pilot, self.role, kind, job.get('params', {}), job.get('rationale'), job.get('delegated_by'))
        fut = asyncio.ensure_future(self._run(job))
        self.running[tid] = fut
        try:
            return await asyncio.shield(fut)
        finally:
            if fut.done():
                self.running.pop(tid, None)

    async def _run(self, job):
        tid, pilot, kind = job['task_id'], job['pilot'], job['kind']
        agent = f'{self.agent}:{pilot}'
        async with self.pilot_locks[pilot]:
            self.store.set_task(tid, 'running')
            started = time.time()
            try:
                p = await self.session(pilot, agent, tid)
                ctx = Ctx(p, self.store, tid, self.config['limits'], agent)
                out = await SKILLS[self.role][kind](ctx, job.get('params', {}))
                result = {'task_id': tid, 'pilot': pilot, 'kind': kind, 'status': 'done', **out}
            except GameError as exc:
                result = {'task_id': tid, 'pilot': pilot, 'kind': kind, 'status': 'failed',
                          'error': f'{exc.code}: {exc.message[:300]}', 'retryable': exc.code in ('not_arrived',)}
            except Uncertain as exc:
                result = {'task_id': tid, 'pilot': pilot, 'kind': kind, 'status': 'failed', 'error': f'uncertain: {exc}',
                          'retryable': True}
            except (Exception, asyncio.CancelledError) as exc:
                # CancelledError here comes from a broken MCP transport, not from shutdown:
                # report it as a failed task instead of killing the A2A request.
                result = {'task_id': tid, 'pilot': pilot, 'kind': kind, 'status': 'failed',
                          'error': f'{type(exc).__name__}: {str(exc)[:300]}', 'retryable': True}
                await self.drop_session(pilot)          # transport problem: reconnect next time
            result['seconds'] = round(time.time() - started, 1)
            self.store.set_task(tid, result['status'], result)
            log('task.' + result['status'], agent, tid,
                console=(result.get('summary') or result.get('error') or '')[:220], kind=kind,
                summary=result.get('summary'), error=result.get('error'), seconds=result['seconds'])
            return result


def main(role, config_path=None):
    config = load_config(config_path)
    setup(config['data_dir'])
    configure_throttle(config['data_dir'], config['limits'].get('mcp_min_interval_seconds', 1.5))
    worker = RoleWorker(config, role)
    url = config['workers'][role]
    log('agent.started', worker.agent, console=f'A2A {role} agent listening on {url} for pilots {config["pilots"]}', url=url)
    serve(url, f'SpaceMolt {role} agent', f'{role} role worker for {config["pilots"]}', DESCRIPTIONS[role],
          worker.handle, worker.received)
