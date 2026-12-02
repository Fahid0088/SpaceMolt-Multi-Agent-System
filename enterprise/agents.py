"""Independent A2A services with role policies and shared durable task identity."""
from __future__ import annotations

import asyncio
import json
import time
from pathlib import Path

import httpx
import uvicorn
from a2a.client import A2ACardResolver, ClientConfig, create_client
from a2a.helpers import get_message_text, new_task_from_user_message, new_text_message, new_text_part
from a2a.server.agent_execution import AgentExecutor
from a2a.server.events import EventQueue
from a2a.server.request_handlers import DefaultRequestHandler
from a2a.server.routes import create_agent_card_routes, create_jsonrpc_routes
from a2a.server.tasks import InMemoryTaskStore, TaskUpdater
from a2a.types import AgentCapabilities, AgentCard, AgentInterface, AgentSkill, Role, SendMessageRequest, TaskState
from starlette.applications import Starlette

from enterprise.game import Game, READS, Rejected, allowed, safety_check, state_view, validate, field
from enterprise.limits import Limits
from enterprise.memory import Memory, canonical
from enterprise.policy import assess
from scripts.evidence import record, scrub


class Engine:
    def __init__(self, config, pilot, role, game_factory=Game):
        self.config, self.pilot, self.role = config, pilot, role
        self.memory = Memory(config['data_dir'])
        self.limits = Limits(config['data_dir'])
        self.game_factory = game_factory

    def event(self, event, task_id=None, **data):
        record(event, agent=self.role + ':' + self.pilot, task_id=task_id,
               data=data, path=Path(self.config['data_dir']) / 'events.jsonl')

    async def handle(self, job):
        if (not isinstance(job, dict) or job.get('pilot') != self.pilot
                or job.get('kind') not in ('assess', 'execute')
                or not isinstance(job.get('task_id'), str) or not 1 <= len(job['task_id']) <= 160):
            raise ValueError('Invalid task envelope for this worker')
        fields={'task_id','pilot','kind'}
        if job['kind']=='execute':
            fields |= {'assessment_id','proposal_index','rationale'}
        if set(job)-fields:
            raise ValueError('Unexpected task envelope fields')
        tid = job['task_id']
        try:
            cached = self.memory.claim(job, self.role)
        except RuntimeError as exc:
            self.event('recovery.pilot_blocked', tid, error=str(exc))
            return {'task_id': tid, 'pilot': self.pilot, 'role': self.role,
                    'status': 'uncertain', 'error': str(exc)}
        if cached is not None:
            self.event('task.duplicate_recovered', tid)
            return cached
        attempted = False
        confirmed = False
        try:
            self.limits.check_runtime(self.config['mode'] == 'assessed')
            if job['kind'] == 'execute':
                basis = self.memory.result(job['assessment_id'], self.pilot, self.role)
                index = job['proposal_index']
                if not isinstance(index, int) or isinstance(index, bool) or not 0 <= index < len(basis['proposals']):
                    raise ValueError('Invalid proposal index')
                if time.time() - basis['observed_at'] > self.config['safety']['max_observation_age_seconds']:
                    raise ValueError('Assessment is stale; request a fresh role assessment')
                proposal = basis['proposals'][index]
                tool, action, args = proposal['tool'], proposal['action'], proposal['arguments']
                allowed(self.role, tool, action)
                if action == 'complete_mission' and self.memory.mission_done(self.pilot, args['id']):
                    raise ValueError('Mission already completed in durable memory')
            async with self.game_factory(self.pilot, lambda event, **data: self.event(event, tid, **data)) as game:
                await game.login()
                if job['kind'] == 'assess':
                    observed = await game.observe(self.role)
                    if self.config['mode'] == 'assessed':
                        player=field(observed['status'],'player') or {}
                        if player.get('username') != self.pilot or player.get('empire') != 'nebula':
                            raise ValueError('Live pilot identity/Nebula empire does not match assessed configuration')
                    decision = assess(self.role, observed, game, self.config['safety'])
                    result = {'task_id': tid, 'pilot': self.pilot, 'status': 'assessed',
                              'observed_at': time.time(), 'observation': observed, **decision}
                    self.memory.observe(self.pilot, self.role, observed)
                else:
                    validate(game.schema(tool), action, args)
                    # Every action is checked against a NEW authenticated ship state,
                    # even when its planning assessment was recently created.
                    before = await game.call('spacemolt', 'get_status')
                    ship = await game.call('spacemolt', 'get_ship')
                    view = state_view(before, ship)
                    route = await game.call('spacemolt', 'find_route', {'id': args['id']}) if action in ('travel', 'jump') else None
                    if action == 'travel':
                        route = await game.local_preflight(ship, view, args['id'])
                    safety_check(action, args, view, self.config['safety'], route)
                    if action == 'sell' and game.supports('spacemolt','get_active_missions'):
                        from enterprise.policy import entries
                        missions=await game.call('spacemolt','get_active_missions')
                        if not isinstance(missions,(dict,list)) or entries(missions,'missions','active_missions'):
                            raise ValueError('Ore is reserved while missions are active; complete mission first')
                    self.limits.check_runtime(self.config['mode'] == 'assessed')
                    self.event('decision.execute', tid, proposal=proposal, rationale=job.get('rationale'))
                    attempted = action not in READS
                    outcome = await game.call(tool, action, args)
                    # Persist acknowledgement immediately, before any follow-up query
                    # could fail. Accepted orders/queued actions are not counted as fills.
                    result = {'task_id': tid, 'pilot': self.pilot, 'role': self.role,
                              'status': 'server_confirmed', 'tool': tool, 'action': action,
                              'arguments': args, 'before': before, 'server_response': outcome}
                    self.memory.finish(tid, result, args['id'] if action == 'complete_mission' else None)
                    confirmed = True
                    self.event('mcp.confirmed', tid, **{k: v for k, v in result.items() if k != 'task_id'})
                    try:
                        result['after'] = await game.call('spacemolt', 'get_status')
                    except Exception:
                        result['after_unavailable'] = True
                        self.event('recovery.after_query_failed', tid)
            self.memory.finish(tid, result)
            self.event('task.completed', tid, status=result['status'])
            return scrub(result)
        except BaseException as exc:
            if confirmed:
                self.event('recovery.confirmed_before_disconnect', tid)
                if not isinstance(exc, Exception):
                    raise
                return scrub(result)
            # Explicit game rejection proves no action was accepted. A network
            # timeout after a mutation was sent leaves the pilot locked.
            uncertain = attempted and not isinstance(exc, Rejected)
            from enterprise.diagnostics import explain_error
            reason=explain_error(exc)
            self.memory.fail(tid, uncertain, reason)
            self.event('task.uncertain' if uncertain else 'task.rejected', tid, error=reason)
            if not isinstance(exc, Exception):
                raise
            return {'task_id': tid, 'pilot': self.pilot, 'role': self.role,
                    'status': 'uncertain' if uncertain else 'rejected', 'error': reason}


class Worker(AgentExecutor):
    def __init__(self, engine):
        self.engine = engine

    async def execute(self, context, event_queue: EventQueue):
        task = context.current_task or new_task_from_user_message(context.message)
        if context.current_task is None:
            await event_queue.enqueue_event(task)
        updater = TaskUpdater(event_queue, task.id, task.context_id)
        self.engine.event('a2a.received', transport_task_id=task.id)
        await updater.update_status(state=TaskState.TASK_STATE_WORKING,
                                    message=new_text_message('Assessing/executing authenticated role objective'))
        try:
            result = await self.engine.handle(json.loads(get_message_text(context.message)))
        except Exception as exc:
            # No raw exception text is returned over A2A: SDK failures can contain
            # credentials embedded in nested HTTP request representations.
            self.engine.event('a2a.invalid_task', error=type(exc).__name__)
            result = {'status': 'rejected', 'error': type(exc).__name__}
        await updater.add_artifact(parts=[new_text_part(json.dumps(scrub(result)), media_type='application/json')])
        state = TaskState.TASK_STATE_FAILED if result['status'] in ('uncertain', 'rejected') else TaskState.TASK_STATE_COMPLETED
        await updater.update_status(state=state, message=new_text_message(result['status']))

    async def cancel(self, context, event_queue):
        # A remote cancellation cannot promise cancellation on the game server.
        updater = TaskUpdater(event_queue, context.task_id, context.context_id)
        await updater.update_status(state=TaskState.TASK_STATE_FAILED,
                                    message=new_text_message('Inspect live state; game mutations cannot be cancelled safely'))


def serve(config, pilot, role):
    settings = next((x for x in config['pilots'] if x['username'] == pilot), None)
    if settings is None:
        raise ValueError('Worker pilot must be present in config')
    url = settings['workers'][role]
    port = int(url.rsplit(':', 1)[1])
    card = AgentCard(name=f'SpaceMolt {role} {pilot}', description='Independent live role assessment and safe MCP execution',
                     version='2.0', default_input_modes=['text/plain'], default_output_modes=['application/json'],
                     capabilities=AgentCapabilities(streaming=False),
                     supported_interfaces=[AgentInterface(protocol_binding='JSONRPC', url=url, protocol_version='1.0')],
                     skills=[AgentSkill(id=role, name=role.title(), description='Assess opportunities, propose actions, execute delegated proposal',
                                        input_modes=['text/plain'], output_modes=['application/json'], tags=['spacemolt', role])])
    handler = DefaultRequestHandler(agent_executor=Worker(Engine(config, pilot, role)),
                                    task_store=InMemoryTaskStore(), agent_card=card)
    app = Starlette(routes=[*create_agent_card_routes(card), *create_jsonrpc_routes(handler, '/')])
    uvicorn.run(app, host='127.0.0.1', port=port, log_level='warning')


async def send_task(url, payload):
    """Decode actual A2A protobuf artifacts and terminal status, never str(response)."""
    async with httpx.AsyncClient(timeout=180) as http:
        card = await A2ACardResolver(httpx_client=http, base_url=url).get_agent_card()
        # Do not trust an advertised remote endpoint with local task data.
        if any(interface.url.rstrip('/') != url.rstrip('/') for interface in card.supported_interfaces):
            raise ValueError('Agent Card endpoint differs from configured loopback URL')
        client = await create_client(card, ClientConfig(streaming=False, httpx_client=http))
        try:
            response = None
            terminal = None
            async for event in client.send_message(SendMessageRequest(
                    message=new_text_message(canonical(payload), role=Role.ROLE_USER))):
                if event.HasField('task'):
                    terminal = event.task.status.state
                    for artifact in event.task.artifacts:
                        for part in artifact.parts:
                            if part.text:
                                response = json.loads(part.text)
                if event.HasField('artifact_update'):
                    for part in event.artifact_update.artifact.parts:
                        if part.text:
                            response = json.loads(part.text)
                if event.HasField('status_update'):
                    terminal = event.status_update.status.state
            if response is None or terminal not in (TaskState.TASK_STATE_COMPLETED, TaskState.TASK_STATE_FAILED):
                raise RuntimeError('A2A returned no terminal structured result')
            if response.get('task_id') not in (None, payload['task_id']):
                raise ValueError('Mismatched A2A application task ID')
            return response
        finally:
            await client.close()
