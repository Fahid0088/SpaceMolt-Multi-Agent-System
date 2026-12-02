"""Strict adapter for the observed MCP status header; retain original evidence.

Only anchored machine-rendered fields are recognized. Unknown state stays unknown.
Nearby player tables and arbitrary descriptions never supply identity or ship data.
"""
import re


def status_identity(value):
    if isinstance(value, dict):
        from enterprise.game import field
        player=field(value,'player')
        return player if isinstance(player,dict) else {}
    if not isinstance(value,str):
        return {}
    header=value.splitlines()[0] if value else ''
    match=re.fullmatch(r'([^\[\]|\r\n]+) \[([a-z]+)\] \| ([0-9,]+)cr \| ([^|\r\n]+)',header)
    if not match:
        return {}
    return {'username':match[1], 'empire':match[2],
            'credits':int(match[3].replace(',','')), 'system_name':match[4]}


def table(text, header):
    """Read one exact tab-separated table, stopping at the first different shape."""
    lines=text.splitlines()
    if header not in lines:
        return []
    columns=header.split('\t')
    rows=[]
    for line in lines[lines.index(header)+1:]:
        cells=line.split('\t')
        if len(cells)!=len(columns):
            break
        rows.append(dict(zip(columns,cells)))
    return rows


def normalize(action, value):
    if not isinstance(value,str):
        return value
    raw={'rendered_text':value}
    if action in ('get_status','get_ship'):
        # Only the leading ship lines can supply numerical safety fields.
        leading='\n'.join(value.splitlines()[:5])
        hull=re.search(r'(?:^|\| | )Hull: (\d+)/(\d+)(?: \||$)',leading,re.M)
        resources=re.search(r'^Fuel: (\d+)/(\d+) \| Cargo: (\d+)/(\d+) \|',leading,re.M)
        if not hull or not resources:
            raise ValueError('Unrecognized MCP ship/status header; safety fields unavailable')
        ship={'hull':int(hull[1]),'max_hull':int(hull[2]),
              'fuel':int(resources[1]),'max_fuel':int(resources[2]),
              'cargo_used':int(resources[3]),'cargo_capacity':int(resources[4])}
        speed=re.search(r'(?:^|\| )Speed: ([0-9.]+)(?: \||$)',leading,re.M)
        if speed:
            ship['speed']=float(speed[1])
        if ship['cargo_used']==0:
            ship['cargo']=[]
        modules=table(value,'id\ttype\tslot\tsize\tstats')
        if modules:
            ship['modules']=[{'id':m['id'],'item_id':m['type'],'slot':m['slot']} for m in modules]
        if action=='get_ship':
            return {**raw,**ship}
        player=status_identity(value)
        if not player:
            raise ValueError('Unrecognized MCP pilot identity header')
        dock=re.search(r'^Docked at: ([a-zA-Z0-9_-]+)$',value,re.M)
        if dock:
            player['docked_at_base']=dock[1]
        # Absence of a docking line is not itself proof of undocked state.
        return {**raw,'player':player,'ship':ship}
    if action=='get_system':
        match=re.match(r'System: (.+) \(([a-zA-Z0-9_-]+)\) \| Empire: ([a-z]+) \|',value)
        if match:
            return {**raw,'id':match[2],'name':match[1],
                    'pois':table(value,'id\tname\ttype\tclass\tbase\tbase_type')}
    if action=='get_poi':
        match=re.match(r'POI: (.+) \(([a-zA-Z0-9_-]+)\) \| Type: ([a-z_]+)',value)
        if match:
            return {**raw,'id':match[2],'name':match[1],'type':match[3]}
    if action=='get_active_missions' and value.rstrip().endswith('No active missions.'):
        return {**raw,'missions':[],'missions_known':True}
    return value
