"""A2A protocol plumbing (a2a-sdk): agent card, JSON-RPC server and client.

The application payload is a JSON object in a text part; the result comes back as a
JSON artifact plus a terminal task state (COMPLETED / FAILED).
"""
import json

import httpx
import uvicorn
from a2a.client import A2ACardResolver, ClientConfig, create_client
from a2a.helpers import get_message_text, new_task_from_user_message, new_text_message, new_text_part
from a2a.server.agent_execution import AgentExecutor
from a2a.server.events import EventQueue
from a2a.server.request_handlers import DefaultRequestHandler
from a2a.server.routes import create_agent_card_routes, create_jsonrpc_routes
from a2a.server.tasks import InMemoryTaskStore, TaskUpdater
from a2a.types import (AgentCapabilities, AgentCard, AgentInterface, AgentSkill, Role, SendMessageRequest,
                       TaskState)
from starlette.applications import Starlette

from mas.log import scrub


class JsonExecutor(AgentExecutor):
    def __init__(self, handler, on_receive=None):
        self.handler, self.on_receive = handler, on_receive

    async def execute(self, context, event_queue: EventQueue):
        task = context.current_task or new_task_from_user_message(context.message)
        if context.current_task is None:
            await event_queue.enqueue_event(task)
        updater = TaskUpdater(event_queue, task.id, task.context_id)
        await updater.update_status(state=TaskState.TASK_STATE_WORKING, message=new_text_message('working'))
        try:
            job = json.loads(get_message_text(context.message))
            if self.on_receive:
                self.on_receive(job, task.id)
            result = await self.handler(job)
        except Exception as exc:
            result = {'status': 'failed', 'error': f'{type(exc).__name__}: {str(exc)[:300]}'}
        await updater.add_artifact(parts=[new_text_part(json.dumps(scrub(result), default=str), media_type='application/json')])
        state = TaskState.TASK_STATE_COMPLETED if result.get('status') == 'done' else TaskState.TASK_STATE_FAILED
        await updater.update_status(state=state, message=new_text_message(result.get('status', 'failed')))

    async def cancel(self, context, event_queue):
        updater = TaskUpdater(event_queue, context.task_id, context.context_id)
        await updater.update_status(state=TaskState.TASK_STATE_FAILED, message=new_text_message('cancel not supported'))


def serve(url, name, description, skills, handler, on_receive=None):
    port = int(url.rsplit(':', 1)[1])
    card = AgentCard(name=name, description=description, version='3.0',
                     default_input_modes=['application/json'], default_output_modes=['application/json'],
                     capabilities=AgentCapabilities(streaming=False),
                     supported_interfaces=[AgentInterface(protocol_binding='JSONRPC', url=url, protocol_version='1.0')],
                     skills=[AgentSkill(id=s, name=s, description=d, input_modes=['application/json'],
                                        output_modes=['application/json'], tags=['spacemolt'])
                             for s, d in skills.items()])
    request_handler = DefaultRequestHandler(agent_executor=JsonExecutor(handler, on_receive),
                                            task_store=InMemoryTaskStore(), agent_card=card)
    app = Starlette(routes=[*create_agent_card_routes(card), *create_jsonrpc_routes(request_handler, '/')])
    uvicorn.run(app, host='127.0.0.1', port=port, log_level='warning')


async def discover(url):
    async with httpx.AsyncClient(timeout=10) as http:
        card = await A2ACardResolver(httpx_client=http, base_url=url).get_agent_card()
        return {'name': card.name, 'skills': [s.id for s in card.skills]}


async def send_task(url, payload, timeout=1800):
    async with httpx.AsyncClient(timeout=httpx.Timeout(timeout, connect=5)) as http:
        card = await A2ACardResolver(httpx_client=http, base_url=url).get_agent_card()
        if any(i.url.rstrip('/') != url.rstrip('/') for i in card.supported_interfaces):
            raise ValueError('Agent card advertises a different endpoint than configured')
        client = await create_client(card, ClientConfig(streaming=False, httpx_client=http))
        try:
            response, terminal = None, None
            async for event in client.send_message(SendMessageRequest(
                    message=new_text_message(json.dumps(payload), role=Role.ROLE_USER))):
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
                raise RuntimeError('A2A returned no terminal result')
            return response
        finally:
            await client.close()
