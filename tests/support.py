"""Synthetic MCP adapter for OFFLINE unit and real-loopback A2A protocol tests.

Only this test module can launch fixture workers. Production CLI always uses Game.
"""
import json
from pathlib import Path
from types import SimpleNamespace

from enterprise.agents import Engine, Worker
from enterprise.game import state_view


SCHEMA = {
    'type': 'object', 'required': ['action'], 'additionalProperties': False,
    'properties': {'action': {'type': 'string', 'enum': [
        'get_status', 'get_ship', 'get_poi', 'get_system', 'get_missions', 'get_active_missions',
        'get_base', 'find_route', 'travel', 'jump', 'dock', 'undock', 'mine', 'sell',
        'complete_mission', 'accept_mission', 'view_market']},
        'id': {'type': 'string'}, 'quantity': {'type': 'integer', 'minimum': 1},
        'auto_list': {'type': 'boolean'}}}


class FixtureGame:
    mutations = 0
    fail_mutation = False
    reject_mutation = False
    fail_after = False
    reads_after = 0

    def __init__(self, pilot, event=lambda *a, **k: None):
        self.pilot, self.event = pilot, event
        self.schemas = {'spacemolt': SimpleNamespace(input_schema=SCHEMA),
                        'spacemolt_market': SimpleNamespace(input_schema=SCHEMA)}

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        pass

    async def login(self):
        pass

    def schema(self, tool):
        return self.schemas[tool].input_schema

    def supports(self, tool, action):
        return action in SCHEMA['properties']['action']['enum']

    async def call(self, tool, action, args=None):
        if action == 'get_status':
            if self.fail_after and type(self).mutations:
                raise TimeoutError('synthetic post-confirmation timeout')
            return {'player': {'username': self.pilot, 'credits': 100}, 'docked': True,
                    'location': {'poi_id': 'fixture_station', 'system_id': 'fixture_system'},
                    'ship': await self.call('spacemolt', 'get_ship')}
        if action == 'get_ship':
            return {'hull': 100, 'max_hull': 100, 'fuel': 50, 'cargo_used': 12,
                    'cargo_capacity': 50, 'cargo': [{'item_id': 'iron_ore', 'quantity': 12}]}
        if action == 'get_poi':
            return {'type': 'station', 'id': 'fixture_station'}
        if action == 'get_system':
            return {'pois': [{'id': 'fixture_belt', 'type': 'asteroid_belt'}]}
        if action in ('get_active_missions', 'get_missions'):
            return {'missions': []}
        if action == 'view_market':
            return {'buy_orders': [{'item_id': 'iron_ore', 'quantity': 20, 'price': 10}]}
        if action == 'find_route':
            return {'estimated_fuel': 10}
        from enterprise.game import READS, Rejected
        if action not in READS:
            if self.reject_mutation:
                raise Rejected('synthetic_rejection')
            type(self).mutations += 1
            if self.fail_mutation:
                raise TimeoutError('synthetic timeout after possible acceptance')
            return {'success': True, 'fixture_only': True, 'action': action}
        return {'fixture_only': True}

    async def observe(self, role):
        status = await self.call('spacemolt', 'get_status')
        ship = await self.call('spacemolt', 'get_ship')
        return {'status': status, 'ship': ship, 'view': state_view(status, ship),
                'get_system': await self.call('spacemolt', 'get_system'),
                'get_poi': await self.call('spacemolt', 'get_poi'),
                'get_active_missions': {'missions': []}, 'market': await self.call('spacemolt_market', 'view_market')}


def config(directory):
    return {'mode': 'practice', 'data_dir': str(directory), 'model': 'fixture',
            'safety': {'min_hull_fraction': 0.7, 'fuel_reserve_fraction': 0.2,
                       'max_sale_quantity': 40, 'max_observation_age_seconds': 90,
                       'max_actions': 10, 'allow_jump': False}}


def serve_fixture(directory, role, port):
    import uvicorn
    from a2a.server.request_handlers import DefaultRequestHandler
    from a2a.server.routes import create_agent_card_routes, create_jsonrpc_routes
    from a2a.server.tasks import InMemoryTaskStore
    from a2a.types import AgentCard, AgentCapabilities, AgentInterface, AgentSkill
    from starlette.applications import Starlette
    card = AgentCard(name='OFFLINE fixture ' + role, description='Synthetic offline test; no gameplay', version='1',
                     default_input_modes=['text/plain'], default_output_modes=['application/json'],
                     capabilities=AgentCapabilities(streaming=False),
                     supported_interfaces=[AgentInterface(protocol_binding='JSONRPC', url=f'http://127.0.0.1:{port}', protocol_version='1.0')],
                     skills=[AgentSkill(id=role, name=role, description='OFFLINE fixture', tags=['test'])])
    handler = DefaultRequestHandler(agent_executor=Worker(Engine(config(directory), 'TEST', role, FixtureGame)),
                                    task_store=InMemoryTaskStore(), agent_card=card)
    app = Starlette(routes=[*create_agent_card_routes(card), *create_jsonrpc_routes(handler, '/')])
    uvicorn.run(app, host='127.0.0.1', port=port, log_level='error')


if __name__ == '__main__':
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument('directory')
    parser.add_argument('role')
    parser.add_argument('port', type=int)
    args = parser.parse_args()
    serve_fixture(args.directory, args.role, args.port)
