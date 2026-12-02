"""Authenticated MCP only. Read queries may retry; mutations never auto-retry."""
from __future__ import annotations

import asyncio
import json
import math
import re
from contextlib import AsyncExitStack
from urllib.parse import urlparse

import keyring
import httpx2
from jsonschema import Draft202012Validator
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from mcp.types import PaginatedRequestParams

from scripts.evidence import remember_secret, scrub

MCP_URL = 'https://game.spacemolt.com/mcp/v2'
READS = {'get_status', 'get_ship', 'get_system', 'get_poi', 'get_missions',
         'get_active_missions', 'completed_missions', 'get_notifications',
         'find_route', 'get_base', 'get_cargo', 'view_market', 'view_orders',
         'analyze_market', 'get_location', 'help', 'inspect'}
COMMON = {'get_status', 'get_ship', 'get_system', 'get_poi', 'get_missions',
          'get_active_missions', 'completed_missions', 'get_base', 'get_cargo',
          'get_location', 'find_route', 'travel', 'dock', 'undock',
          'accept_mission', 'complete_mission'}
ALLOWED = {
    'mining': {'spacemolt': COMMON | {'mine'}},
    'trading': {'spacemolt': COMMON | {'sell'},
                'spacemolt_market': {'view_market', 'analyze_market', 'view_orders'}},
}


class Rejected(RuntimeError):
    """The game explicitly rejected a request (as opposed to a transport failure)."""
    def __init__(self, code='game_error', detail=None):
        self.code = code
        self.detail=str(scrub(detail))[:600] if detail else None
        super().__init__('SpaceMolt rejected request: ' + code + (': '+self.detail if self.detail else ''))


def error_code(value):
    if isinstance(value, dict):
        error = value.get('error')
        if error or value.get('success') is False:
            if isinstance(error, dict):
                return str(error.get('code', 'game_error'))
            return str(error or 'game_error')[:100]
        if value.get('type') == 'error':
            return str(value.get('code', 'game_error'))
    return None


def unpack(result):
    structured = getattr(result, 'structured_content', getattr(result, 'structuredContent', None))
    texts = [c.text for c in getattr(result, 'content', []) if getattr(c, 'type', None) == 'text']
    body = structured if structured is not None else '\n'.join(texts)
    if isinstance(body, str):
        try:
            body = json.loads(body)
        except ValueError:
            pass
    code = error_code(body)
    if code or getattr(result, 'is_error', getattr(result, 'isError', False)):
        # MCP servers often put the reason only in text content and set isError.
        # A generic label previously discarded this decisive login diagnostic.
        error_body=body
        for text in texts:
            try:
                parsed=json.loads(text)
            except ValueError:
                continue
            text_code=error_code(parsed)
            if text_code:
                code=text_code
                error_body=parsed
                break
        if isinstance(error_body,dict):
            error=error_body.get('error',error_body)
            detail=(error.get('message') or error.get('detail') or error.get('reason')) if isinstance(error,dict) else error
            detail=detail or error_body.get('message') or '\n'.join(texts)
        else:
            detail=error_body or '\n'.join(texts)
        if not code:
            match=re.search(r'\b(invalid_credentials|invalid_password|invalid_login|authentication_failed|player_not_found|user_not_found|username_not_found|account_not_found|rate_limited|too_many_requests|session_invalid|not_authenticated)\b',str(detail),re.I)
            code=match.group(1).lower() if match else 'mcp_error'
        raise Rejected(code,detail)
    return body


def field(value, *names):
    """Find a named response member, preserving dictionaries and lists."""
    if isinstance(value, dict):
        for name in names:
            if name in value:
                return value[name]
        for item in value.values():
            found = field(item, *names)
            if found is not None:
                return found
    return None


def numeric(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def state_view(status, ship=None):
    """Conservative adapter. Unknown safety fields stay unknown and block mutations.

    Typed get_status/get_ship responses are retained beside this view for the
    planner and evidence. Do not infer safety from free-form prose.
    """
    if not isinstance(status, dict):
        raise ValueError('Structured get_status is required for safe operation')
    ship = ship or field(status, 'ship') or {}
    if isinstance(ship, dict) and isinstance(ship.get('ship'), dict):
        ship = {**ship, **ship['ship']}
    player = field(status, 'player') or {}
    location = field(status, 'location') or {}
    cargo = field(ship, 'cargo')
    if isinstance(cargo, dict):
        cargo = cargo.get('items', [])
    items = {}
    for item in cargo or []:
        if isinstance(item, dict):
            ident = item.get('item_id', item.get('id'))
            quantity = item.get('quantity')
            if ident and numeric(quantity):
                items[ident] = quantity
    def scalar(obj, name, *aliases):
        value = field(obj, name, *aliases)
        if isinstance(value, dict):
            return value.get('current', value.get('value'))
        return value
    hull_data = field(ship, 'hull')
    max_hull = field(ship, 'max_hull', 'hull_max')
    if max_hull is None and isinstance(hull_data, dict):
        max_hull = hull_data.get('max')
    docked = field(status, 'docked', 'is_docked')
    if docked is None and isinstance(player, dict) and 'docked_at_base' in player:
        docked = bool(player['docked_at_base'])
    return {
        'hull': scalar(ship, 'hull'),
        'max_hull': max_hull,
        'fuel': scalar(ship, 'fuel'),
        'cargo_used': scalar(ship, 'cargo_used', 'cargo_space_used'),
        'cargo_capacity': scalar(ship, 'cargo_capacity', 'cargo_space'),
        'cargo': items,
        'docked': docked,
        'poi_id': field(location, 'poi_id') or field(player, 'current_poi') or field(status, 'poi_id'),
        'system_id': field(location, 'system_id') or field(player, 'current_system') or field(status, 'system_id'),
        'credits': field(player, 'credits'),
        'in_combat': field(status, 'in_combat'),
    }


def allowed(role, tool, action):
    if action not in ALLOWED.get(role, {}).get(tool, set()):
        raise ValueError('Action not allowed for role: ' + role + '/' + tool + '/' + action)


def validate(schema, action, arguments):
    if not isinstance(arguments, dict):
        raise ValueError('MCP arguments must be an object')
    reserved = {'action', 'session_id', 'password', 'username', 'token', 'registration_code'}
    if reserved.intersection(arguments):
        raise ValueError('Task arguments contain reserved authentication/action fields')
    props = schema.get('properties', {})
    unknown = set(arguments) - set(props)
    if unknown:
        raise ValueError('Fields absent from discovered MCP schema: ' + ','.join(sorted(unknown)))
    data = {'action': action, **arguments}
    # Authentication is added by Game.call. Do not waive any other required field.
    schema = {**schema, 'required': [k for k in schema.get('required', []) if k != 'session_id']}
    errors = list(Draft202012Validator(schema).iter_errors(data))
    if errors:
        raise ValueError('MCP schema validation failed at ' + '.'.join(map(str, errors[0].path)))
    return data


def safety_check(action, args, view, limits, route=None):
    if action in READS:
        return
    if not numeric(view['hull']) or not numeric(view['max_hull']) or view['max_hull'] <= 0:
        raise ValueError('Ship hull safety fields unavailable')
    if view['hull'] / view['max_hull'] < limits['min_hull_fraction']:
        raise ValueError('Hull below mission safety limit')
    if view.get('in_combat') is True:
        raise ValueError('Mutations blocked while in combat')
    if action in ('travel', 'jump', 'mine', 'dock') and view['docked'] is not False:
        raise ValueError('Action requires confirmed undocked state')
    if action in ('sell', 'accept_mission', 'complete_mission', 'undock') and view['docked'] is not True:
        raise ValueError('Action requires confirmed docked state')
    if action == 'jump' and not limits['allow_jump']:
        raise ValueError('Inter-system jumps are disabled by the configured safety limit')
    if action in ('travel', 'jump'):
        # The official find_route response is checked at runtime. Unknown versions
        # fail closed rather than guessing distance/fuel conversions.
        cost = field(route, 'local_roundtrip_fuel') if action == 'travel' else field(route, 'estimated_fuel')
        fuel = view['fuel']
        if not numeric(cost) or cost < 0 or not numeric(fuel):
            raise ValueError('Route lacks typed fuel cost or ship fuel is unknown')
        if fuel < cost * (1 + limits['fuel_reserve_fraction']):
            raise ValueError('Insufficient route fuel including reserve')
    if action == 'mine':
        used, cap = view['cargo_used'], view['cargo_capacity']
        if not numeric(used) or not numeric(cap) or used >= cap:
            raise ValueError('No confirmed cargo space available')
    if action == 'sell':
        quantity = args.get('quantity')
        if (not isinstance(quantity, int) or isinstance(quantity, bool) or quantity < 1
                or quantity > limits['max_sale_quantity']):
            raise ValueError('Sale quantity outside configured bounds')
        if quantity > view['cargo'].get(args.get('id'), 0):
            raise ValueError('Cannot sell more than confirmed cargo')
        if args.get('auto_list') is True:
            raise ValueError('Only immediate exchange fills are permitted')


def local_travel_bound(ship, system, origin, destination, module_penalty):
    """Conservative round-trip local fuel, separate from find_route jump fuel.

    Formula: official docs/guides/fuel. Ignore beneficial skill/efficiency
    reductions; use scale 5 if class scale isn't reported (documented maximum).
    Unknown module penalties cannot be treated as zero.
    """
    if isinstance(ship.get('ship'), dict):
        ship = {**ship, **ship['ship']}
    speed = field(ship, 'speed')
    scale = field(ship, 'scale')
    scale = scale if numeric(scale) else 5
    if not numeric(speed) or speed <= 0 or not numeric(module_penalty) or module_penalty < 0:
        raise ValueError('Local travel needs typed speed and verified module penalties')
    pois = field(system, 'pois', 'points_of_interest')
    if not isinstance(pois, list):
        raise ValueError('Charted POI positions unavailable')
    def position(ident):
        poi = next((p for p in pois if p.get('id') == ident), None)
        pos = poi.get('position', {}) if poi else {}
        if not numeric(pos.get('x')) or not numeric(pos.get('y')):
            raise ValueError('Local travel requires both charted POI coordinates')
        return pos['x'], pos['y']
    ax, ay = position(origin)
    bx, by = position(destination)
    distance = math.hypot(ax-bx, ay-by)
    charged = distance if distance <= 4 else math.sqrt(4*distance)
    one_way = max(1, math.ceil(scale**1.5 * speed * charged * 0.07 * (1+module_penalty/100)))
    return {'local_roundtrip_fuel': 2*one_way, 'one_way_fuel_bound': one_way, 'distance_au': distance}


class Game:
    def __init__(self, username, event=lambda *a, **k: None, endpoint=MCP_URL):
        parsed = urlparse(endpoint)
        if parsed.scheme != 'https' or parsed.hostname != 'game.spacemolt.com' or parsed.path != '/mcp/v2':
            raise ValueError('Credentials may only go to the official SpaceMolt MCP v2 endpoint')
        self.username, self.event, self.endpoint = username, event, endpoint
        self.session_id = None

    async def __aenter__(self):
        from enterprise.diagnostics import error_details
        for attempt in range(2):
            try:
                return await self._connect_once()
            except Exception as exc:
                network_types={'ConnectTimeout','ConnectError','ConnectionError','ReadTimeout','ReadError','TimeoutError'}
                if attempt or not any(item['type'] in network_types for item in error_details(exc)):
                    raise
                self.event('recovery.connection_retry',attempt=2)
                await asyncio.sleep(1)

    async def _connect_once(self):
        self.stack = AsyncExitStack()
        try:
            http_client=await self.stack.enter_async_context(httpx2.AsyncClient(
                timeout=httpx2.Timeout(45,connect=10,write=10,pool=10)))
            read, write = await self.stack.enter_async_context(streamable_http_client(self.endpoint,http_client=http_client))
            self.session = await self.stack.enter_async_context(ClientSession(read, write, read_timeout_seconds=45))
            await self.session.initialize()
            self.schemas = {}
            cursor = None
            while True:
                response = await self.session.list_tools(params=PaginatedRequestParams(cursor=cursor))
                self.schemas.update({tool.name: tool for tool in response.tools})
                cursor = getattr(response, 'next_cursor', None)
                if not cursor:
                    break
            self.event('mcp.initialized', tools=list(self.schemas))
            return self
        except BaseException:
            await self.stack.aclose()
            raise

    async def __aexit__(self, *exc):
        return await self.stack.__aexit__(*exc)

    async def login(self):
        password = keyring.get_password('spacemolt-course-test', self.username)
        if not password:
            raise ValueError('No saved credential for ' + self.username + '; use pilot_setup.py status')
        remember_secret(password)
        spec = self.schemas.get('spacemolt_auth')
        if not spec:
            raise ValueError('Authentication tool missing from discovery')
        args = {'action': 'login', 'username': self.username, 'password': password}
        Draft202012Validator(spec.input_schema).validate(args)
        raw = await self.session.call_tool('spacemolt_auth', args)
        body = unpack(raw)
        self.session_id = field(body, 'session_id', 'sessionId')
        if not self.session_id and isinstance(field(body, 'session'), dict):
            self.session_id = field(body, 'session').get('id')
        if not self.session_id:
            text='\n'.join(c.text for c in raw.content if getattr(c,'type',None)=='text')
            match = re.search(r'Session ID:\s*([A-Za-z0-9_-]+)', text)
            if match:
                self.session_id = match[1]
        if self.session_id:
            remember_secret(self.session_id)
        # MCP transport can bind the authenticated session. Only send a session_id
        # argument when advertised by discovery, never invent one.
        self.event('mcp.authenticated', pilot=self.username)

    def schema(self, tool):
        if tool not in self.schemas:
            raise ValueError('Tool absent from live discovery: ' + tool)
        return self.schemas[tool].input_schema

    def supports(self, tool, action):
        if tool not in self.schemas:
            return False
        rule = self.schema(tool).get('properties', {}).get('action', {})
        if 'enum' in rule:
            return action in rule['enum']
        # Current v2 discovery uses a string action and lists supported commands
        # at the start of description lines instead of an enum.
        return bool(re.search(r'^\s{2}'+re.escape(action)+r'(?:\(|\s)',
                              self.schemas[tool].description or '',re.M))

    async def call(self, tool, action, arguments=None):
        schema = self.schema(tool)
        args = validate(schema, action, arguments or {})
        if 'session_id' in schema.get('properties', {}) and self.session_id:
            args['session_id'] = self.session_id
        for attempt in range(2 if action in READS else 1):
            self.event('mcp.call', tool=tool, action=action, arguments=arguments or {})
            try:
                body = unpack(await self.session.call_tool(tool, args))
                from enterprise.text_state import normalize
                body = normalize(action,body)
                self.event('mcp.response', tool=tool, action=action, response=scrub(body))
                return body
            except Rejected as exc:
                if action in READS and attempt == 0 and exc.code in ('session_invalid', 'not_authenticated', 'session_expired'):
                    await self.login()
                    if 'session_id' in schema.get('properties', {}) and self.session_id:
                        args['session_id'] = self.session_id
                    self.event('recovery.reauthenticated', action=action)
                    continue
                raise
            except Exception:
                if action not in READS or attempt:
                    raise
                self.event('recovery.read_retry', action=action)
                await asyncio.sleep(1)
        raise RuntimeError('MCP query failed')

    async def observe(self, role):
        status = await self.call('spacemolt', 'get_status')
        ship = await self.call('spacemolt', 'get_ship')
        result = {'status': status, 'ship': ship, 'view': state_view(status, ship)}
        for action in ('get_system', 'get_poi', 'get_active_missions', 'get_missions'):
            if not self.supports('spacemolt', action):
                continue
            if action == 'get_missions' and result['view']['docked'] is not True:
                continue
            try:
                result[action] = await self.call('spacemolt', action)
            except Rejected as exc:
                result[action] = {'unavailable': exc.code}
        # The text status names the docked base, while get_poi supplies the POI ID.
        poi=result.get('get_poi')
        if isinstance(poi,dict) and isinstance(poi.get('id'),str):
            result['view']['poi_id']=poi['id']
        if role == 'trading' and result['view']['docked'] is True:
            if self.supports('spacemolt_market', 'view_market'):
                result['market'] = await self.call('spacemolt_market', 'view_market')
        return result

    async def local_preflight(self, ship, view, destination):
        details = ship.get('ship', ship)
        modules = details.get('modules')
        if not isinstance(modules, list):
            raise ValueError('Module list unavailable; cannot bound local travel fuel')
        penalty = 0
        for module in modules:
            stats = field(module, 'stats') if isinstance(module, dict) else None
            if not isinstance(stats, dict):
                ident = (module.get('item_id') or module.get('module_id') or module.get('id')) if isinstance(module, dict) else module
                if not isinstance(ident, str) or not self.supports('spacemolt', 'inspect'):
                    raise ValueError('Cannot inspect module fuel penalties')
                catalog = await self.call('spacemolt', 'inspect', {'id': ident})
                stats = field(catalog, 'stats')
            if not isinstance(stats, dict):
                raise ValueError('Module stats unavailable; cannot bound fuel penalty')
            efficiency = stats.get('fuel_efficiency', stats.get('fuelEfficiency', 0))
            if not numeric(efficiency):
                raise ValueError('Unknown module fuel efficiency')
            penalty += max(0, -efficiency)
        origin=view['poi_id']
        if not origin:
            current=await self.call('spacemolt','get_poi')
            origin=current.get('id') if isinstance(current,dict) else None
        if not isinstance(origin,str):
            raise ValueError('Cannot confirm current POI for local fuel check')
        pois=[]
        for ident in (origin,destination):
            inspected=await self.call('spacemolt','inspect',{'id':ident})
            summary=field(inspected,'summary')
            if not isinstance(summary,dict) or summary.get('id')!=ident:
                raise ValueError('Live POI coordinates unavailable for fuel check')
            pois.append(summary)
        return local_travel_bound(ship, {'pois':pois}, origin, destination, penalty)
