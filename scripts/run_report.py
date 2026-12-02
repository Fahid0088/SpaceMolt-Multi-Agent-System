"""Summarize actual saved observations without inventing missing counters."""
import json

from enterprise.game import field, numeric
from scripts.evidence import scrub

COUNTERS=('credits_earned','credits_spent','ore_mined','trades_completed',
          'exchange_items_sold','distance_traveled','systems_explored')


def snapshots(events,pilots):
    first,last={},{}
    for event in events:
        if event.get('event')!='mcp.response':
            continue
        data=event.get('data',{})
        if data.get('action')!='get_status':
            continue
        player=field(data.get('response',{}),'player')
        if not isinstance(player,dict) or player.get('username') not in pilots:
            continue
        name=player['username']
        stats=player.get('stats')
        if isinstance(stats,dict):
            first.setdefault(name,stats)
            last[name]=stats
    return first,last


def combined(values,names,key):
    numbers=[values.get(name,{}).get(key) for name in names]
    return sum(numbers) if all(numeric(value) for value in numbers) else None


def overview(config,events,usage,baseline=None):
    names=[p['username'] for p in config['pilots']]
    first,last=snapshots(events,names)
    rows=['# Generated run evidence summary','',
          'Generated from saved MCP responses and shared accounting, not a claim of live public-profile verification.',
          'Offline verification transcripts use synthetic game responses and are not gameplay results. See docs/REPORT.md for evidence limits.',
          'Unknown means that this exact counter field was not present in captured typed observations. No missing values are filled with zero.','',
          '## Group pilots','']
    rows.extend('- ['+name+'](https://spacemolt.com/player/'+name+')' for name in names)
    rows.extend(['','PDF account-name format matches: '+str(config['assignment_names_match'])+'. Instructor acceptance of different names is not verified.','',
                 '## Latest observed counters','',
                 '| Exact game counter field | '+names[0]+' | '+names[1]+' | Combined |',
                 '|---|---:|---:|---:|'])
    def show(value):
        return str(value) if numeric(value) else 'Unknown'
    for key in COUNTERS:
        rows.append('| '+key+' | '+' | '.join(show(last.get(name,{}).get(key)) for name in names)+' | '+show(combined(last,names,key))+' |')
    confirmed=[event for event in events if event.get('event')=='mcp.confirmed']
    mutations=[event for event in confirmed if event.get('data',{}).get('action') not in ('get_status','get_ship','get_poi','get_system','find_route')]
    rows.extend(['','## Recorded execution','',
                 'Server-confirmed action records: '+str(len(confirmed))+'. State-changing action records: '+str(len(mutations))+'.',
                 'An acknowledgement is not automatically a filled sale or an earned statistic. Confirm the receipt and public counter.','',
                 'Confirmed actions in this saved log: '+json.dumps([{'pilot':e.get('data',{}).get('pilot'), 'action':e.get('data',{}).get('action'), 'time_utc':e.get('time_utc')} for e in confirmed])+'.',
                 'A state-changing action such as undocking does not establish mining, revenue or a filled trade.',
                 'Runtime is an accounting snapshot and may include an open session; it is not a final duration or proof of productive activity.','',
                 '## Shared model/runtime ledger','', '```json',json.dumps(usage,indent=2),'```','',
                 '## Baseline comparison',''])
    if baseline:
        baseline_config,baseline_events,baseline_usage=baseline
        baseline_names=[p['username'] for p in baseline_config['pilots']]
        before_base,after_base=snapshots(baseline_events,baseline_names)
        rows.extend(['Counter deltas between first/last captured observations. Check that runs have comparable starting conditions and equal elapsed time; assessed lifetime totals alone are not a controlled experiment.','',
                     '| Counter | Deterministic practice baseline delta | Selected MAS run delta |',
                     '|---|---:|---:|'])
        for key in COUNTERS:
            a,b=combined(before_base,baseline_names,key),combined(after_base,baseline_names,key)
            c,d=combined(first,names,key),combined(last,names,key)
            baseline_delta=b-a if numeric(a) and numeric(b) else None
            mas_delta=d-c if numeric(c) and numeric(d) else None
            rows.append('| '+key+' | '+show(baseline_delta)+' | '+show(mas_delta)+' |')
        rows.extend(['','Baseline usage ledger:','', '```json',json.dumps(baseline_usage,indent=2),'```'])
    else:
        rows.append('No baseline run was supplied. Run the deterministic baseline on separate practice pilots and record a fair comparison.')
    rows.extend(['','## Before submission','',
                 'Complete docs/REPORT.md and docs/PROFILES.json with student IDs, assigned group number, verified public counters, genuine sale evidence and a measured baseline interpretation. Show both profiles and perform the individual live defense.'])
    return '\n'.join(rows)+'\n'
