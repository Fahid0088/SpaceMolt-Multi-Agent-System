"""Resource and logistics agents independently assess live opportunities.

Workers generate grounded proposals; the LLM coordinator allocates work across
pilots. No invented POI, item, mission ID or price enters the proposal catalogue.
"""
import json
import re

from enterprise.game import ALLOWED, field, numeric, validate


def entries(value, *keys):
    if isinstance(value, list):
        return [x for x in value if isinstance(x, dict)]
    found = field(value, *keys)
    if isinstance(found, list):
        return [x for x in found if isinstance(x, dict)]
    if isinstance(found, dict):
        return [{'id': k, **v} for k, v in found.items() if isinstance(v, dict)]
    return []


def assess(role, observation, game, limits):
    view = observation['view']
    proposals = []
    def add(action, args, reason, priority=0, tool='spacemolt'):
        if action not in ALLOWED[role].get(tool, set()) or not game.supports(tool, action):
            return
        try:
            validate(game.schema(tool), action, args)
        except ValueError:
            return
        proposals.append({'tool': tool, 'action': action, 'arguments': args,
                          'reason': reason, 'priority': priority})

    add('get_status', {}, 'Observe safely when no productive action is justified', -10)
    pois = entries(observation.get('get_system', {}), 'pois', 'points_of_interest')
    at = observation.get('get_poi', {})
    active = entries(observation.get('get_active_missions', {}), 'missions', 'active_missions')
    active_response=observation.get('get_active_missions')
    missions_known=isinstance(active_response,(dict,list)) and not (
        isinstance(active_response,dict) and 'unavailable' in active_response)
    used, capacity = view['cargo_used'], view['cargo_capacity']
    full = numeric(used) and numeric(capacity) and used >= capacity * 0.8
    ore = sum(q for ident, q in view['cargo'].items() if 'ore' in ident)
    deposits = entries(at, 'resources')
    known_remaining = [r['remaining'] for r in deposits if numeric(r.get('remaining'))]
    depleted = bool(deposits) and len(known_remaining) == len(deposits) and all(q <= 0 for q in known_remaining)
    facts = {'cargo_ore_units': ore, 'cargo_near_capacity': full,
             'known_pois': len(pois), 'active_missions': len(active),
             'deposit_depleted': depleted, 'observed_resources': deposits}
    if view['docked'] is True:
        for mission in active:
            ident = mission.get('id', mission.get('mission_id'))
            if isinstance(ident, str):
                add('complete_mission', {'id': ident},
                    'Claim only if the live mission requirements shown in this assessment are met', 8)
        if role == 'mining':
            available = entries(observation.get('get_missions', {}), 'missions', 'available_missions')
            for mission in available:
                ident = mission.get('id', mission.get('mission_id'))
                text = json.dumps(mission).lower()
                if ident and re.search(r'mining|ore|supply', text) and not active:
                    add('accept_mission', {'id': ident},
                        'Local resource mission; compare requirement, deposit and reward before selection', 5)
        if role == 'trading':
            market = observation.get('market', {})
            # Every proposed sale is of cargo actually held. LLM assesses demand
            # using the fresh book. Worker caps quantity again immediately before
            # sending; an empty book is a game rejection, never a fabricated sale.
            for ident, quantity in view['cargo'].items():
                # Reserve held ore while a mission is active. This conservative
                # rule does not depend on the model following a reservation hint.
                if quantity >= 1 and 'ore' in ident and not active and missions_known:
                    add('sell', {'id': ident, 'quantity': min(int(quantity), limits['max_sale_quantity']), 'auto_list': False},
                        'Sell mined surplus into current bids; preserve quantities required by active missions', 10)
            facts['market_available'] = bool(market)
            facts['mission_cargo_reserved'] = bool(active)
        if not full:
            add('undock', {}, 'Leave station to acquire resources or follow a justified route', 1)
    elif view['docked'] is False:
        description = json.dumps(at).lower()
        if role == 'mining' and not full and not depleted and any(x in description for x in ('asteroid', 'ore', 'mining', 'resource')):
            add('mine', {}, 'Extract at the observed deposit while cargo space remains', 9)
        if any(x in description for x in ('station', 'base')):
            add('dock', {}, 'Dock for missions and exchange access', 8 if ore else 2)
        for poi in pois:
            ident = poi.get('id', poi.get('poi_id'))
            if not isinstance(ident, str) or ident == view['poi_id']:
                continue
            text = json.dumps(poi).lower()
            if any(x in text for x in ('station', 'base')):
                add('travel', {'id': ident}, 'Return held cargo to a charted station; route fuel preflight required', 7 if ore or full else 0)
            if role == 'mining' and not full and any(x in text for x in ('asteroid', 'belt', 'mining')):
                add('travel', {'id': ident}, 'Select a charted deposit; compare observed richness and route cost', 6)
    proposals.sort(key=lambda x: x['priority'], reverse=True)
    return {'role': role, 'facts': facts, 'proposals': proposals[:20],
            'analysis': ('Rank local mission rewards and resource richness; leave depleted deposits and return before cargo fills.'
                         if role == 'mining' else
                         'Compare cargo against active mission requirements and current exchange bids; prefer immediate genuine fills and short delivery routes.')}
