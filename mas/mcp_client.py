"""Authenticated SpaceMolt MCP v2 session for one pilot.

Connection, initialize, tool discovery (list_tools) and login are reused from
enterprise.game.Game. Every call is validated against the discovered input schema
before it is sent, logged with sanitized arguments, and classified as ok / error.
Queries may be retried; a mutation is retried ONLY when the server explicitly
rejected it (rate limit / busy), never after a timeout (outcome unknown).
"""
import asyncio
import json
import re
import sqlite3
import time
from pathlib import Path

from jsonschema import Draft202012Validator

from enterprise.game import Game
from mas.log import log, short

RETRY_CODES = ('rate_limit', 'rate_limited', 'too_many', 'action_pending', 'pending_action', 'busy',
               'in_progress', 'cooldown', 'already_acting', 'in_transit', 'mid-travel')
SESSION_CODES = ('session_invalid', 'session_expired', 'not_authenticated', 'invalid_session', 'no_session')

QUERIES = {'get_status', 'get_ship', 'get_system', 'get_poi', 'get_missions', 'get_active_missions',
           'get_cargo', 'get_location', 'get_queue', 'get_player', 'find_route', 'view_market', 'inspect',
           'completed_missions', 'help', 'get_nearby', 'get_notifications', 'view_orders', 'analyze_market'}


class GameError(RuntimeError):
    def __init__(self, action, code, message):
        self.action, self.code, self.message = action, code, message
        super().__init__(f'{action} rejected: {code}: {message[:200]}')


class Uncertain(RuntimeError):
    """A mutation was sent but no answer arrived; the game state must be re-read."""


class Resp:
    def __init__(self, text, data):
        self.text, self.data = text, data

    def __repr__(self):
        return short(self.data if self.data else self.text, 200)


def to_int(value):
    try:
        return int(str(value).replace(',', '').replace('cr', '').strip())
    except ValueError:
        return None


def table(text, must_have):
    """Parse the first tab-separated table whose header contains all `must_have` columns."""
    lines = text.splitlines()
    for i, line in enumerate(lines):
        cols = line.strip().split('\t')
        if len(cols) > 1 and all(c in cols for c in must_have):
            rows = []
            for row in lines[i + 1:]:
                cells = row.strip().split('\t')
                if len(cells) < 2:
                    break
                rows.append(dict(zip(cols, cells)))
            return rows
    return []


def parse_status(text):
    s = {}
    m = re.match(r'(.+?) \[([a-z_]+)\] \| ([\d,]+)cr \| (.+)', text)
    if m:
        s.update(username=m[1], empire=m[2], credits=to_int(m[3]), system_name=m[4].strip())
    m = re.search(r'Hull: (\d+)/(\d+)', text)
    if m:
        s.update(hull=int(m[1]), hull_max=int(m[2]))
    m = re.search(r'Fuel: (\d+)/(\d+) \| Cargo: (\d+)/(\d+)', text)
    if m:
        s.update(fuel=int(m[1]), fuel_max=int(m[2]), cargo_used=int(m[3]), cargo_cap=int(m[4]))
    m = re.search(r'^Docked at: (\S+)', text, re.M)
    s['docked_at'] = m[1] if m else None
    m = re.search(r'^Connections: (.+)$', text, re.M)
    s['connections'] = [c.strip() for c in m[1].split(',')] if m else []
    s['in_combat'] = bool(re.search(r'^(In combat|Battle:)', text, re.M))
    return s


def parse_cargo(text, data=None):
    """Return {item_id: quantity}. Accepts structured data or the text table/lines."""
    items = {}

    def walk(v):
        if isinstance(v, dict):
            ident = v.get('item_id') or v.get('id')
            qty = v.get('quantity', v.get('qty'))
            if isinstance(ident, str) and isinstance(qty, int):
                items[ident] = items.get(ident, 0) + qty
            for x in v.values():
                walk(x)
        elif isinstance(v, list):
            for x in v:
                walk(x)
    if isinstance(data, (dict, list)):
        walk(data.get('cargo', data) if isinstance(data, dict) else data)
        if items:
            return items
    if not text or 'Cargo is empty' in text:
        return {}
    for key in (['item_id', 'quantity'], ['id', 'quantity'], ['item_id', 'qty'], ['item', 'qty'], ['id', 'qty']):
        rows = table(text, key)
        if rows:
            for r in rows:
                q = to_int(r.get(key[1], ''))
                if q is not None:
                    # The cargo table shows display names ("Iron Ore"); item ids are snake_case ("iron_ore").
                    ident = re.sub(r'[^a-z0-9]+', '_', r[key[0]].lower()).strip('_')
                    items[ident] = items.get(ident, 0) + q
            return items
    # Fallback line formats: "Iron Ore (iron_ore) x30", "iron_ore: 30", "30x iron_ore"
    for m in re.finditer(r'\(([a-z0-9_]+)\)\D{0,12}?(\d[\d,]*)', text):
        items[m[1]] = to_int(m[2])
    if not items:
        for m in re.finditer(r'\b([a-z][a-z0-9]*_[a-z0-9_]+)\b\s*[:x=]\s*(\d+)', text):
            items[m[1]] = int(m[2])
    return items


def parse_missions(text):
    out = []
    for block in re.split(r'^--- ', text or '', flags=re.M)[1:]:
        m = re.match(r'(.+?) \[([A-Za-z0-9_-]+)\] \(([a-z_]+), difficulty (\d+)\)', block)
        if not m:
            continue
        reward = re.search(r'Rewards?: ([\d,]+)cr', block)
        objectives = [o.strip() for o in re.findall(r'^\s+- (.+)$', block, re.M)]
        ids = re.findall(r'\b[0-9a-f]{24,40}\b', block)
        out.append({'id': m[2], 'title': m[1].strip(), 'type': m[3], 'difficulty': int(m[4]),
                    'reward_cr': to_int(reward[1]) if reward else 0, 'objectives': objectives,
                    'instance_ids': ids, 'text': block[:600]})
    return out


def parse_market(text):
    rows = table(text, ['item_id', 'best_sell', 'best_buy'])
    out = {}
    for r in rows:
        out[r['item_id']] = {'best_sell': to_int(r.get('best_sell') or '') , 'best_buy': to_int(r.get('best_buy') or ''),
                             'sell_qty': to_int(r.get('sell_qty') or '0') or 0, 'buy_qty': to_int(r.get('buy_qty') or '0') or 0,
                             'category': r.get('category')}
    return out


def parse_system(text):
    m = re.search(r'^System: (.+?) \(([a-z0-9_]+)\)', text or '', re.M)
    pois = table(text or '', ['id', 'name', 'type'])
    conns = table(text or '', ['system_id', 'name', 'distance'])
    return {'id': m[2] if m else None, 'name': m[1] if m else None,
            'pois': [{'id': p['id'], 'name': p['name'], 'type': p['type'], 'base': p.get('base', ''),
                      'base_type': p.get('base_type', '')} for p in pois],
            'connections': [{'id': c['system_id'], 'name': c['name'], 'distance': c['distance']} for c in conns]}


def parse_poi(text):
    m = re.match(r'POI: (.+?) \(([a-z0-9_]+)\) \| Type: ([a-z_]+)', text or '')
    base = re.search(r'^Station: .+? \(([a-z0-9_]+)\)', text or '', re.M)
    deposits = []
    for r in table(text or '', ['resource', 'richness', 'remaining']):
        deposits.append({'ore': re.sub(r'[^a-z0-9]+', '_', r['resource'].lower()).strip('_'),
                         'richness': to_int(r.get('richness', '0')) or 0, 'remaining': to_int(r.get('remaining', '0')) or 0,
                         'supports_power': to_int(r.get('supports_power', '0')) or 0, 'workable': r.get('workable')})
    ores = [d['ore'] for d in deposits] or sorted(set(re.findall(r'\b([a-z]+_(?:ore|ice|gas|crystal|glass))\b', text or '')))
    return {'id': m[2] if m else None, 'name': m[1] if m else None, 'type': m[3] if m else None,
            'base_id': base[1] if base else None, 'resources': ores, 'deposits': deposits}


THROTTLE = {'path': None, 'interval': 1.5}
OWNERS = []             # session owner tasks, kept referenced (see Pilot._start_owner)


def configure_throttle(data_dir, interval=1.5):
    THROTTLE['path'], THROTTLE['interval'] = str(Path(data_dir) / 'mcp_throttle.sqlite3'), interval
    with sqlite3.connect(THROTTLE['path'], timeout=30) as db:
        db.execute('CREATE TABLE IF NOT EXISTS slot(k INTEGER PRIMARY KEY, next REAL)')


async def throttle():
    """Cross-process request spacing: all agent processes share one IP, and the
    SpaceMolt server answers bursts with HTTP 429. Each call reserves the next slot."""
    if not THROTTLE['path']:
        return
    def reserve():
        db = sqlite3.connect(THROTTLE['path'], timeout=30)
        try:
            db.execute('BEGIN IMMEDIATE')
            row = db.execute('SELECT next FROM slot WHERE k=1').fetchone()
            now = time.time()
            start = max(now, row[0] if row else 0)
            db.execute('INSERT OR REPLACE INTO slot VALUES(1, ?)', (start + THROTTLE['interval'],))
            db.commit()
            return start - now
        finally:
            db.close()
    wait = await asyncio.to_thread(reserve)
    if wait > 0:
        await asyncio.sleep(wait)


class Pilot:
    """`async with Pilot(name, agent, task_id) as p:` -> connected, discovered, logged in."""

    def __init__(self, username, agent, task_id=None):
        self.username, self.agent, self.task_id = username, agent, task_id
        self.game = None

    def _game_event(self, event, **data):
        if event in ('mcp.initialized',):
            log('mcp.initialized', self.agent, self.task_id, console=f'MCP v2 initialized; discovered {len(data.get("tools", []))} tools',
                tools=data.get('tools'))
        elif event == 'mcp.authenticated':
            log('mcp.authenticated', self.agent, self.task_id, console=f'logged in as {self.username}', pilot=self.username)
        elif event.startswith('recovery'):
            log(event, self.agent, self.task_id, **data)

    async def __aenter__(self):
        await self.connect()
        return self

    async def connect(self):
        """Open MCP session + login. The server refuses rapid back-to-back session
        creation (-32603), so retry with growing back-off."""
        for attempt in range(6):
            try:
                for _ in range(3):                      # connect + list_tools + login = 3 requests
                    await throttle()
                await self._start_owner()
                return self
            except Exception as exc:
                er = getattr(exc, 'error', None)
                wait = 10 * (attempt + 1)
                log('recovery.connect_retry', self.agent, self.task_id,
                    console=f'MCP session for {self.username} refused ({getattr(er, "message", type(exc).__name__)}); retry in {wait}s',
                    attempt=attempt + 1, error=str(getattr(er, 'message', exc))[:200])
                await asyncio.sleep(wait)
        raise ConnectionError(f'could not open MCP session for {self.username}')

    async def _start_owner(self):
        """The MCP client keeps an anyio task group open for the life of the session. That
        group must be entered AND exited by the same task, so each session gets its own
        long-lived owner task. A2A request tasks only send calls through it; they never own
        it, so a request ending (or a reconnect) cannot cancel another request's work."""
        ready, stop = asyncio.get_running_loop().create_future(), asyncio.Event()
        game = Game(self.username, event=self._game_event)

        async def own():
            try:
                await game.__aenter__()
                try:
                    await game.login()
                    ready.set_result(True)
                    await stop.wait()
                finally:
                    try:
                        await game.__aexit__(None, None, None)
                    except BaseException:
                        pass
            except BaseException as exc:          # surface connect/login failure to connect()
                if not ready.done():
                    ready.set_exception(exc if isinstance(exc, Exception) else RuntimeError(repr(exc)))
        task = asyncio.create_task(own())
        await ready
        self.game, self._stop, self._owner = game, stop, task
        OWNERS.append(task)

    async def close(self):
        stop = getattr(self, '_stop', None)
        if stop is not None:
            stop.set()                             # the owner task exits its own task group
        self._stop = None

    async def __aexit__(self, *exc):
        await self.close()
        return False

    def schema_check(self, tool, payload):
        schema = self.game.schema(tool)
        props = schema.get('properties', {})
        unknown = set(payload) - set(props)
        if unknown:
            raise ValueError('argument not in discovered MCP schema: ' + ','.join(sorted(unknown)))
        relaxed = {**schema, 'required': [r for r in schema.get('required', []) if r != 'session_id']}
        errors = list(Draft202012Validator(relaxed).iter_errors(payload))
        if errors:
            raise ValueError('MCP schema validation failed: ' + errors[0].message[:200])

    async def _raw(self, tool, payload):
        await throttle()
        slow = payload.get('action') in ('travel', 'jump', 'dock', 'undock')   # these block for game ticks
        res = await asyncio.wait_for(self.game.session.call_tool(tool, payload), timeout=300 if slow else 90)
        dump = res.model_dump()
        text = '\n'.join(c.get('text', '') for c in dump.get('content', []) if c.get('type') == 'text')
        data = dump.get('structuredContent') or dump.get('structured_content')
        if data is None:
            try:
                parsed = json.loads(text)
                data = parsed if isinstance(parsed, dict) else None
            except ValueError:
                pass
        err = None
        if dump.get('isError') or dump.get('is_error'):
            err = data.get('error', data) if isinstance(data, dict) else text
        elif isinstance(data, dict) and (data.get('error') or data.get('success') is False):
            err = data.get('error') or data
        if err is not None:
            if isinstance(err, dict):
                code = str(err.get('code') or err.get('error') or 'game_error')
                message = str(err.get('message') or err.get('detail') or json.dumps(err)[:300])
            else:
                text_err = str(err)
                m = re.search(r'\b([a-z]+(?:_[a-z]+)+)\b', text_err)
                code, message = (m[1] if m else 'game_error'), text_err
            return None, (code, message)
        return Resp(text, data), None

    async def call(self, action, tool='spacemolt', quiet=False, **args):
        if getattr(self, 'needs_reconnect', False):
            self.needs_reconnect = False
            log('recovery.reconnect', self.agent, self.task_id, console='renewing MCP session after a transport failure')
            await asyncio.sleep(5)
            await self.close()
            await self.connect()
        payload = {'action': action, **{k: v for k, v in args.items() if v is not None}}
        self.schema_check(tool, payload)
        if self.game.session_id and 'session_id' in self.game.schema(tool).get('properties', {}):
            payload['session_id'] = self.game.session_id
        mutation = action not in QUERIES
        for attempt in range(8):
            if not quiet:
                log('mcp.call', self.agent, self.task_id, console=f'{tool}.{action} {short(args, 120)}',
                    pilot=self.username, tool=tool, action=action, arguments=args)
            try:
                resp, err = await self._raw(tool, payload)
            except asyncio.TimeoutError:
                if mutation:
                    raise Uncertain(f'{action} timed out; outcome unknown')
                await asyncio.sleep(2)
                continue
            except Exception as exc:
                if mutation:
                    self.needs_reconnect = True          # the session is probably dead; renew before next call
                    raise Uncertain(f'{action} transport failure {type(exc).__name__}; outcome unknown')
                if attempt >= 3:
                    raise
                er = getattr(exc, 'error', None)
                log('recovery.query_retry', self.agent, self.task_id, action=action, error=type(exc).__name__,
                    message=str(getattr(er, 'message', exc))[:200])
                await asyncio.sleep(10 * (attempt + 1))  # server 429s: back off, do not reconnect at once
                if attempt >= 2:                     # session may be dead: open a fresh one
                    await self.close()
                    await self.connect()
                    if 'session_id' in payload:
                        payload['session_id'] = self.game.session_id
                continue
            if err is None:
                if not quiet or mutation:
                    log('mcp.ok' if not mutation else 'mcp.confirmed', self.agent, self.task_id,
                        console=f'{action} -> {short(resp.data if resp.data else resp.text, 170)}',
                        pilot=self.username, tool=tool, action=action,
                        response=resp.data if resp.data else resp.text[:1500])
                return resp
            code, message = err
            low = (code + ' ' + message).lower()
            if any(c in low for c in SESSION_CODES) and attempt < 2:
                log('recovery.reauthenticate', self.agent, self.task_id, action=action, code=code)
                await self.game.login()
                if 'session_id' in payload:
                    payload['session_id'] = self.game.session_id
                continue
            if any(c in low for c in RETRY_CODES) and attempt < 7:
                log('recovery.rate_wait', self.agent, self.task_id, console=f'{action} busy/rate-limited ({code}); waiting one tick',
                    action=action, code=code)
                await asyncio.sleep(10)
                continue
            log('mcp.rejected', self.agent, self.task_id, console=f'{action} REJECTED {code}: {short(message, 150)}',
                pilot=self.username, tool=tool, action=action, arguments=args, code=code, message=message[:800])
            raise GameError(action, code, message)
        raise GameError(action, 'retries_exhausted', 'still busy after retries')

    # ---------------- convenience reads ----------------
    async def wait_idle(self, max_seconds=420):
        """Wait until the ship has no pending action (travel/jump/dock take game ticks)."""
        start = time.time()
        while time.time() - start < max_seconds:
            q = await self.call('get_queue', quiet=True)
            text = (q.text or '').lower()
            if 'no pending' in text or (isinstance(q.data, dict) and not q.data.get('pending') and not q.data.get('queue')):
                return True
            await asyncio.sleep(8)
        return False

    async def status(self):
        r = await self.call('get_status', quiet=True)
        s = parse_status(r.text)
        c = await self.call('get_cargo', quiet=True)
        s['cargo'] = parse_cargo(c.text, c.data)
        s['cargo_text'] = (c.text or '')[:600]
        p = await self.call('get_poi', quiet=True)
        poi = parse_poi(p.text)
        s['poi_id'], s['poi_type'], s['poi_resources'] = poi['id'], poi['type'], poi['resources']
        s['poi_text'] = (p.text or '')[:900]
        return s
