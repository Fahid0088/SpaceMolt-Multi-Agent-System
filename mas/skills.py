"""Role skills executed by the A2A worker agents over authenticated MCP.

Mining agent : mining_run
Trading agent: observe, accept_missions, complete_missions, market_buy, sell_cargo,
               explore_jump, refuel

Rules every skill follows:
  * preconditions are re-checked against a FRESH game read (never the planner's copy)
  * every non-repeatable mutation is wrapped in once(): the step is written as 'sent'
    before the MCP call and 'ok' after; a restarted worker reconciles a 'sent' step
    from live state instead of sending it again (no duplicate sale/buy/accept)
  * the result carries a fresh snapshot so the coordinator plans from new evidence
"""
import asyncio
import re
import time

from mas.log import log
from mas.mcp_client import GameError, Uncertain, parse_cargo, parse_market, parse_missions, parse_poi, parse_system, to_int


def ore_id(name):
    return re.sub(r'[^a-z0-9]+', '_', name.lower()).strip('_')


def mission_needs(missions):
    """{'mine': {iron_ore: 30}, 'buy': 10, 'sell': 10} from objective texts."""
    need = {'mine': {}, 'buy': 0, 'sell': 0}
    for m in missions:
        for o in m.get('objectives', []):
            # Active missions add live progress: "Mine 30 units of Iron Ore: 1/30" / "...: 10/10 [DONE]"
            prog = re.search(r':\s*(\d+)/(\d+)(?:\s*\[DONE\])?\s*$', o)
            done = int(prog[1]) if prog else 0
            o = re.sub(r':\s*\d+/\d+(?:\s*\[DONE\])?\s*$', '', o)
            mm = re.match(r'Mine (\d+) units? of (.+?)(?:\s*\(.*)?$', o)
            if mm:
                key = ore_id(mm[2])
                left = max(0, int(mm[1]) - done)
                if left:
                    need['mine'][key] = need['mine'].get(key, 0) + left
            mb = re.match(r'Buy (\d+) units?', o)
            if mb:
                need['buy'] = max(need['buy'], int(mb[1]) - done)
            ms = re.match(r'Sell (\d+) units?', o)
            if ms and 'wreck' not in o:
                need['sell'] = max(need['sell'], int(ms[1]) - done)
    return need


def mission_ready(m):
    """True when every objective of an ACTIVE mission shows progress n/n (or a check mark)."""
    objs = m.get('objectives', [])
    if not objs:
        return False
    for o in objs:
        prog = re.search(r'(\d+)/(\d+)(?:\s*\[DONE\])?\s*$', o)
        if prog and int(prog[1]) >= int(prog[2]):
            continue
        if re.search(r'(✓|\[x\]|\[DONE\]|complete)', o, re.I):
            continue
        return False
    return True


class Ctx:
    def __init__(self, pilot, store, task_id, limits, agent):
        self.p, self.store, self.task_id, self.limits, self.agent = pilot, store, task_id, limits, agent
        self.name = pilot.username

    def log(self, event, console=None, **data):
        log(event, self.agent, self.task_id, console=console, pilot=self.name, **data)

    async def once(self, step, send, reconcile):
        """Execute a non-repeatable mutation at most once per task (survives restarts)."""
        prior = self.store.step(self.task_id, step)
        if prior and prior['status'] == 'ok':
            self.log('task.step_skipped', f'{step} already confirmed earlier for this task; not resent', step=step)
            return {'replayed': True}
        if prior and prior['status'] == 'sent':
            done = await reconcile()
            self.log('recovery.reconcile', f'{step}: interrupted earlier; live state says {"DONE" if done else "NOT done"}',
                     step=step, done=bool(done))
            if done:
                self.store.mark_step(self.task_id, step, 'ok', response={'reconciled': True})
                return {'reconciled': True}
        self.store.mark_step(self.task_id, step, 'sent')
        try:
            resp = await send()
        except GameError as exc:
            self.store.mark_step(self.task_id, step, 'error', response={'code': exc.code, 'message': exc.message[:500]})
            raise
        self.store.mark_step(self.task_id, step, 'ok', response=resp.data if resp.data else resp.text[:3000])
        return resp


# ---------------------------------------------------------------- observation
async def snapshot(ctx):
    p = ctx.p
    s = await p.status()
    sysr = await p.call('get_system', quiet=True)
    s['system'] = parse_system(sysr.text)
    if s['system'].get('id'):          # ground truth for exploration: systems actually observed
        visited = ctx.store.fact(f'visited:{ctx.name}', [])
        if s['system']['id'] not in visited:
            ctx.store.set_fact(f'visited:{ctx.name}', visited + [s['system']['id']])
    am = await p.call('get_active_missions', quiet=True)
    s['active_missions_text'] = (am.text or '')[:2500]
    s['active_missions'] = parse_missions(am.text)
    if not s['active_missions'] and 'No active missions' not in (am.text or ''):
        # Unknown layout: fall back to bracketed template ids found in the text.
        ids = re.findall(r'\[([a-z0-9_]+)\]', am.text or '')
        s['active_missions'] = [{'id': i, 'title': i, 'objectives': [], 'instance_ids': []} for i in dict.fromkeys(ids)]
    if s.get('docked_at'):
        ms = await p.call('get_missions', quiet=True)
        s['available_missions'] = parse_missions(ms.text)
        mk = await p.call('view_market', tool='spacemolt_market', quiet=True)
        s['market'] = parse_market(mk.text)
    # Authoritative cumulative counters (the same numbers the public Service Record shows).
    pl = await p.call('get_player', quiet=True)
    m = re.search(r'^Stats: (.+)$', pl.text or '', re.M)
    if m:
        # "earned:2,117cr, spent:1,448cr, mined:48, ... distance:867 AU" (thousands separators!)
        stats = {k: int(v.replace(',', '')) for k, v in re.findall(r'([a-z_]+):\s*(\d[\d,]*)', m[1])}
        s['stats'] = stats
        ctx.store.set_fact(f'stats:{ctx.name}', stats)
    s['observed_by'] = ctx.agent
    team = ctx.store.facts_like('')
    s['memory'] = {k: v for k, v in team.items() if k.startswith(('deposits:', 'explored:', 'jumps:'))}
    return s


async def observe(ctx, params):
    snap = await snapshot(ctx)
    return {'summary': f"observed {ctx.name}: {snap.get('credits')}cr, cargo {snap.get('cargo_used')}/{snap.get('cargo_cap')}, "
                       f"docked={snap.get('docked_at')}", 'snapshot': snap}


def credit_delta(ctx, before, after, kind):
    if before is None or after is None:
        return
    delta = after - before
    if delta > 0:
        ctx.store.add_to_fact(f'earned:{ctx.name}', delta)
    elif delta < 0:
        ctx.store.add_to_fact(f'spent:{ctx.name}', -delta)
    ctx.log('ledger.credits', f'credits {before} -> {after} ({delta:+d}) after {kind}', before=before, after=after, delta=delta)


async def require_docked(ctx):
    s = await ctx.p.status()
    if not s.get('docked_at'):
        raise GameError('precondition', 'not_docked', 'this task needs the ship docked at a station')
    return s


# ---------------------------------------------------------------- trading skills
async def accept_missions(ctx, params):
    s = await require_docked(ctx)
    accepted, failed = [], []
    for mid in params['mission_ids']:
        async def check(mid=mid):
            am = await ctx.p.call('get_active_missions', quiet=True)
            return mid in (am.text or '')
        try:
            r = await ctx.once(f'accept:{mid}', lambda mid=mid: ctx.p.call('accept_mission', id=mid), check)
            accepted.append(mid)
            if hasattr(r, 'data') and r.data:
                ctx.store.set_fact(f'accepted:{ctx.name}:{mid}', r.data)
        except GameError as exc:
            failed.append({'mission_id': mid, 'code': exc.code, 'message': exc.message[:200]})
    snap = await snapshot(ctx)
    return {'summary': f'accepted {accepted}; failed {[f["mission_id"] for f in failed]}', 'accepted': accepted,
            'failed': failed, 'snapshot': snap}


async def complete_missions(ctx, params):
    s = await require_docked(ctx)
    before = s.get('credits')
    am = await ctx.p.call('get_active_missions', quiet=True)
    missions = parse_missions(am.text)
    ids = [m['id'] for m in missions] or re.findall(r'\[([a-z0-9_]+)\]', am.text or '')
    if params.get('mission_ids'):                      # only the ones the coordinator saw as ready
        ids = [i for i in ids if i in params['mission_ids']] or ids
    done, pending = [], []
    for mid in dict.fromkeys(ids):
        candidates = [mid]
        info = next((m for m in missions if m['id'] == mid), None)
        if info:
            candidates += info.get('instance_ids', [])
        for cid in candidates:
            async def check(mid=mid):
                a = await ctx.p.call('get_active_missions', quiet=True)
                return mid not in (a.text or '')
            try:
                r = await ctx.once(f'complete:{cid}', lambda cid=cid: ctx.p.call('complete_mission', id=cid), check)
                ctx.store.record_mission(ctx.name, mid, getattr(r, 'data', None) or getattr(r, 'text', '')[:1000])
                done.append(mid)
                break
            except GameError as exc:
                pending.append({'mission_id': mid, 'code': exc.code, 'message': exc.message[:160]})
                if 'not_found' not in exc.code and 'invalid' not in exc.code:
                    break
    after = (await ctx.p.status()).get('credits')
    credit_delta(ctx, before, after, 'complete_missions')
    snap = await snapshot(ctx)
    return {'summary': f'completed {done}; not ready {[p["mission_id"] for p in pending]}; credits {before}->{after}',
            'completed': done, 'not_ready': pending, 'snapshot': snap}


async def market_buy(ctx, params):
    s = await require_docked(ctx)
    item, qty = params['item_id'], int(params['quantity'])
    mk = parse_market((await ctx.p.call('view_market', tool='spacemolt_market', quiet=True)).text)
    ask = (mk.get(item) or {}).get('best_sell')
    if not ask or ask > ctx.limits['max_unit_buy_price']:
        raise GameError('precondition', 'price_guard', f'{item} ask {ask} exceeds max unit price {ctx.limits["max_unit_buy_price"]}')
    spent = ctx.store.fact('spent_total', 0)
    if spent + ask * qty * 1.2 > ctx.limits['max_total_spend_credits']:
        raise GameError('precondition', 'spend_guard', 'team spending cap would be exceeded')
    before_qty = s['cargo'].get(item, 0)

    async def check():
        st = await ctx.p.status()
        return st['cargo'].get(item, 0) >= before_qty + qty
    await ctx.once(f'buy:{item}:{qty}', lambda: ctx.p.call('buy', id=item, quantity=qty), check)
    after = await ctx.p.status()
    credit_delta(ctx, s.get('credits'), after.get('credits'), 'buy')
    if s.get('credits') and after.get('credits') is not None:
        ctx.store.add_to_fact('spent_total', max(0, s['credits'] - after['credits']))
    snap = await snapshot(ctx)
    return {'summary': f'bought {qty} {item} at ~{ask}cr; credits {s.get("credits")}->{after.get("credits")}', 'snapshot': snap}


async def sell_cargo(ctx, params):
    s = await require_docked(ctx)
    mk = parse_market((await ctx.p.call('view_market', tool='spacemolt_market', quiet=True)).text)
    sold, skipped = [], []
    for entry in params['items']:
        item, qty = entry['item_id'], int(entry['quantity'])
        have = s['cargo'].get(item, 0)
        bid = (mk.get(item) or {}).get('best_buy')
        if have < 1 or not bid or (mk[item].get('buy_qty') or 0) < 1:
            skipped.append({'item_id': item, 'reason': f'have {have}, live bid {bid}'})
            continue
        qty = min(qty, have)

        async def check(item=item, have=have, qty=qty):
            st = await ctx.p.status()
            return st['cargo'].get(item, 0) <= have - qty
        try:
            r = await ctx.once(f'sell:{item}:{qty}', lambda item=item, qty=qty: ctx.p.call('sell', id=item, quantity=qty), check)
            sold.append({'item_id': item, 'quantity': qty, 'bid': bid, 'response': getattr(r, 'data', None)})
        except GameError as exc:
            skipped.append({'item_id': item, 'reason': exc.code})
    after = await ctx.p.status()
    credit_delta(ctx, s.get('credits'), after.get('credits'), 'sell')
    if sold:
        ctx.store.add_to_fact(f'sales:{ctx.name}', len(sold))
        ctx.store.add_to_fact(f'units_sold:{ctx.name}', sum(x['quantity'] for x in sold))
    snap = await snapshot(ctx)
    return {'summary': f'sold {[(x["item_id"], x["quantity"]) for x in sold]}; skipped {skipped}; credits {s.get("credits")}->{after.get("credits")}',
            'sold': sold, 'skipped': skipped, 'snapshot': snap}


async def refuel(ctx, params):
    s = await require_docked(ctx)
    await ctx.once('refuel', lambda: ctx.p.call('refuel'), lambda: _true())
    after = await ctx.p.status()
    credit_delta(ctx, s.get('credits'), after.get('credits'), 'refuel')
    if s.get('credits') and after.get('credits') is not None:
        ctx.store.add_to_fact('spent_total', max(0, s['credits'] - after['credits']))
    return {'summary': f'refuelled {s.get("fuel")} -> {after.get("fuel")}', 'snapshot': await snapshot(ctx)}


async def _true():
    return True


# ---------------------------------------------------------------- movement helpers
async def undock_if_needed(ctx):
    s = await ctx.p.status()
    if s.get('docked_at'):
        try:
            await ctx.p.call('undock')
        except Uncertain as exc:
            ctx.log('recovery.undock_uncertain', f'{exc}; verifying from live state', error=str(exc))
            await asyncio.sleep(10)
        await ctx.p.wait_idle()
    return await ctx.p.status()


def station_poi(system):
    for poi in system.get('pois', []):
        if poi.get('base') or poi.get('type') == 'station':
            return poi['id']
    return None


async def go_to(ctx, poi_id):
    s = await ctx.p.status()
    if s.get('poi_id') == poi_id:
        return s
    try:
        await ctx.p.call('travel', id=poi_id)
    except Uncertain as exc:          # travel is safe to verify from live state
        ctx.log('recovery.travel_uncertain', f'{exc}; verifying position from live state', error=str(exc))
        await asyncio.sleep(20)
    await ctx.p.wait_idle()
    s = await ctx.p.status()
    if s.get('poi_id') != poi_id:
        ctx.log('recovery.travel_check', f'after travel POI is {s.get("poi_id")}, expected {poi_id}; waiting', poi=s.get('poi_id'))
        await ctx.p.wait_idle(240)
        s = await ctx.p.status()
    return s


async def return_and_dock(ctx):
    system = parse_system((await ctx.p.call('get_system', quiet=True)).text)
    station = station_poi(system)
    if not station:
        raise GameError('precondition', 'no_station', 'no station in this system')
    s = await go_to(ctx, station)
    if not s.get('docked_at'):
        try:
            await ctx.p.call('dock')
        except Uncertain as exc:
            ctx.log('recovery.dock_uncertain', f'{exc}; verifying from live state', error=str(exc))
            await asyncio.sleep(10)
        await ctx.p.wait_idle()
    return await ctx.p.status()


# ---------------------------------------------------------------- mining skill
STOP_CODES = ('cargo_full', 'too_sparse', 'depleted', 'no_resource', 'nothing_to_mine', 'no_deposit', 'not_minable',
              'no_mining', 'requires', 'invalid_poi', 'cannot_mine', 'no_equipment', 'harvester')


async def mining_run(ctx, params):
    lim = ctx.limits
    belt, target, target_qty = params['belt_id'], params.get('target_ore'), int(params.get('target_qty') or 0)
    max_mines = min(int(params.get('max_mines') or lim['max_mines_per_run']), lim['max_mines_per_run'])
    s = await ctx.p.status()
    start_cargo = dict(s.get('cargo', {}))
    if s.get('hull') and s['hull'] / s['hull_max'] < lim['min_hull_fraction']:
        raise GameError('precondition', 'hull_low', 'hull below safety limit; repair first')
    if s.get('cargo_cap') and s['cargo_cap'] - s['cargo_used'] < 5:
        raise GameError('precondition', 'cargo_full', 'no cargo space to mine into')
    await undock_if_needed(ctx)
    s = await go_to(ctx, belt)
    if s.get('poi_id') != belt:
        raise GameError('travel', 'not_arrived', f'could not reach {belt}')
    poi = parse_poi((await ctx.p.call('get_poi')).text)
    remaining = sum(d['remaining'] for d in poi['deposits'] if (d.get('workable') or 'yes') == 'yes')
    ctx.store.set_fact(f'deposits:{belt}', {'system': s.get('system_name'), 'remaining_total': remaining,
                                            'deposits': {d['ore']: d['remaining'] for d in poi['deposits']}, 'at': time.time()})
    ctx.log('mining.deposits', f'{belt}: ' + ', '.join(f'{d["ore"]}={d["remaining"]}' for d in poi['deposits']),
            belt=belt, deposits=poi['deposits'])
    mined, stop_reason, mines = {}, 'max_mines', 0
    if poi['deposits'] and remaining < 3:
        stop_reason, max_mines = 'belt_depleted_on_arrival', 0
    for i in range(max_mines):
        try:
            r = await ctx.p.call('mine')
            mines += 1
        except GameError as exc:
            if any(c in (exc.code + exc.message).lower() for c in STOP_CODES):
                stop_reason = exc.code + ': ' + exc.message[:80]
                if not mined and any(w in (exc.code + exc.message).lower() for w in ('require', 'harvester', 'depleted', 'sparse', 'no_equipment')):
                    # Nothing this ship can extract here: remember it so the planner stops choosing it,
                    # and remember WHICH equipment would unlock it (for the buy_equipment option).
                    needs = re.search(r'need an? ([a-z]+ harvester)', exc.message.lower())
                    ctx.store.set_fact(f'deposits:{belt}', {
                        'system': s.get('system_name'), 'system_id': (parse_system((await ctx.p.call('get_system', quiet=True)).text)).get('id'),
                        'remaining_total': 0, 'deposits': {d['ore']: d['remaining'] for d in poi['deposits']},
                        'remaining_if_equipped': remaining, 'needs': needs[1].replace(' ', '_') if needs else None,
                        'unworkable': exc.message[:120], 'at': time.time()})
                break
            raise
        except Uncertain:
            lost = getattr(ctx, '_lost', 0) + 1
            ctx._lost = lost
            ctx.log('recovery.mine_timeout', f'mine reply lost ({lost}); backing off 10s, session renewed (mining is safe to repeat)')
            if lost >= 5:
                stop_reason = 'transport_unstable'
                break
            await asyncio.sleep(10)
            continue
        ctx._lost = 0
        if i % 5 == 4 or i == max_mines - 1:
            st = await ctx.p.status()
            mined = {k: v - start_cargo.get(k, 0) for k, v in st['cargo'].items() if v - start_cargo.get(k, 0) > 0}
            ctx.log('mining.progress', f'{mines} mine actions; mined so far {mined}; cargo {st.get("cargo_used")}/{st.get("cargo_cap")}',
                    mined=mined, cargo_used=st.get('cargo_used'))
            if st.get('cargo_cap') and st['cargo_cap'] - st['cargo_used'] < 3:
                stop_reason = 'cargo_full'
                break
            if target and target_qty and mined.get(target, 0) >= target_qty:     # newly mined only
                stop_reason = 'target_reached'
                break
            if st.get('hull') and st['hull'] / st['hull_max'] < lim['min_hull_fraction']:
                stop_reason = 'hull_low'
                break
            if i >= 9 and not mined:
                stop_reason = 'no_yield'
                break
    st = await return_and_dock(ctx)
    mined = {k: v - start_cargo.get(k, 0) for k, v in st['cargo'].items() if v - start_cargo.get(k, 0) > 0}
    total = sum(mined.values())
    if total:
        ctx.store.add_to_fact(f'ore_mined:{ctx.name}', total)
    snap = await snapshot(ctx)
    return {'summary': f'{mines} mines at {belt}: mined {mined} (stop: {stop_reason}); docked at {st.get("docked_at")}',
            'mined': mined, 'stop_reason': stop_reason, 'deposits': poi['resources'], 'snapshot': snap}


# ---------------------------------------------------------------- exploration (logistics)
async def explore_jump(ctx, params):
    target = params['system_id']
    used = ctx.store.fact(f'jumps:{ctx.name}', 0)
    if used >= ctx.limits['max_jumps_per_pilot']:
        raise GameError('precondition', 'jump_cap', 'jump allowance used')
    s = await ctx.p.status()
    if target not in s.get('connections', []):
        raise GameError('precondition', 'not_adjacent', f'{target} not in connections {s.get("connections")}')
    if s.get('fuel') is not None and s['fuel'] < ctx.limits['min_fuel_fraction'] * s['fuel_max']:
        raise GameError('precondition', 'fuel_low', 'refuel first')
    route = await ctx.p.call('find_route', id=target)
    ctx.log('explore.route', route.text[:200])
    await undock_if_needed(ctx)

    async def check():
        sysr = parse_system((await ctx.p.call('get_system', quiet=True)).text)
        return sysr.get('id') == target
    # Count the jump BEFORE sending it: a lost reply must never allow a second jump.
    ctx.store.set_fact(f'jumps:{ctx.name}', used + 1)
    try:
        await ctx.once(f'jump:{target}', lambda: ctx.p.call('jump', id=target), check)
    except Uncertain as exc:
        ctx.log('recovery.jump_uncertain', f'{exc}; re-reading live location instead of resending', error=str(exc))
        await asyncio.sleep(45)
        if not await check():
            await ctx.p.wait_idle(240)
            if not await check():
                raise GameError('jump', 'not_arrived', f'jump to {target} not confirmed by live state')
        ctx.store.mark_step(ctx.task_id, f'jump:{target}', 'ok', response={'reconciled_after_uncertain': True})
    await ctx.p.wait_idle(300)
    system = parse_system((await ctx.p.call('get_system')).text)
    if system.get('id') == target:
        explored = ctx.store.fact(f'explored:{ctx.name}', [])
        ctx.store.set_fact(f'explored:{ctx.name}', sorted(set(explored + [target])))
    st = await return_and_dock(ctx)
    snap = await snapshot(ctx)
    return {'summary': f'jumped to {system.get("name")} ({system.get("id")}); docked at {st.get("docked_at")}',
            'system': system, 'snapshot': snap}


async def buy_equipment(ctx, params):
    """Buy ONE module on the exchange and install it (e.g. ice_harvester_i to unlock an ice field)."""
    item = params['item_id']
    s = await require_docked(ctx)
    mk = parse_market((await ctx.p.call('view_market', tool='spacemolt_market', quiet=True)).text)
    ask = (mk.get(item) or {}).get('best_sell')
    if not ask or ask > params['max_price'] or ask > (s.get('credits') or 0):
        raise GameError('precondition', 'price_guard', f'{item} ask {ask} vs max {params["max_price"]}, credits {s.get("credits")}')

    async def bought():
        return (await ctx.p.status())['cargo'].get(item, 0) >= 1 or await installed()

    async def installed():
        ship = await ctx.p.call('get_ship', quiet=True)
        return item in (ship.text or '')
    if not await installed():
        await ctx.once(f'buy_module:{item}', lambda: ctx.p.call('buy', id=item, quantity=1), bought)
        after = await ctx.p.status()
        credit_delta(ctx, s.get('credits'), after.get('credits'), 'buy_equipment')
        ctx.store.add_to_fact('spent_total', max(0, (s.get('credits') or 0) - (after.get('credits') or 0)))
        await ctx.once(f'install:{item}', lambda: ctx.p.call('install_mod', id=item), installed)
    ok = await installed()
    if ok:
        ctx.store.set_fact(f'equipment:{ctx.name}', sorted(set(ctx.store.fact(f'equipment:{ctx.name}', []) + [item])))
    snap = await snapshot(ctx)
    return {'summary': f'{item} bought at {ask}cr and {"installed" if ok else "NOT installed"}', 'snapshot': snap}


async def store_cargo(ctx, params):
    """Logistics: move unsellable cargo into this station's personal storage (reversible)
    so the hold has room for the next mining run."""
    s = await require_docked(ctx)
    items = [{'item_id': i['item_id'], 'quantity': min(int(i['quantity']), s['cargo'].get(i['item_id'], 0))}
             for i in params['items'] if s['cargo'].get(i['item_id'], 0) > 0]
    if not items:
        raise GameError('precondition', 'nothing_to_store', 'none of those items are in cargo')

    async def check():
        st = await ctx.p.status()
        return all(st['cargo'].get(i['item_id'], 0) <= s['cargo'][i['item_id']] - i['quantity'] for i in items)
    await ctx.once('store:' + ','.join(f'{i["item_id"]}:{i["quantity"]}' for i in items),
                   lambda: ctx.p.call('deposit', tool='spacemolt_storage', target='self', items=items), check)
    snap = await snapshot(ctx)
    return {'summary': f'stored {[(i["item_id"], i["quantity"]) for i in items]} at {s.get("docked_at")}; '
                       f'cargo now {snap.get("cargo_used")}/{snap.get("cargo_cap")}', 'snapshot': snap}


async def dock(ctx, params):
    """Logistics: travel to this system's station and dock (e.g. after arriving by jump)."""
    st = await return_and_dock(ctx)
    return {'summary': f'docked at {st.get("docked_at")}', 'snapshot': await snapshot(ctx)}


SKILLS = {
    'mining': {'mining_run': mining_run, 'observe': observe},
    'trading': {'observe': observe, 'accept_missions': accept_missions, 'complete_missions': complete_missions,
                'market_buy': market_buy, 'sell_cargo': sell_cargo, 'explore_jump': explore_jump, 'refuel': refuel,
                'dock': dock, 'buy_equipment': buy_equipment, 'store_cargo': store_cargo},
}
