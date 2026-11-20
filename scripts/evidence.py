"""Append-only JSONL events with secret redaction and independent timestamps."""
from __future__ import annotations
import json, re, time
from datetime import datetime, timezone
from pathlib import Path

SENSITIVE=('password','api_key','token','registration_code','session_id','authorization','secret','cookie')
KEYPAT=re.compile(r'\bgsk_[A-Za-z0-9_-]{15,}\b')
KNOWN_SECRETS=set()
LABELLED_SECRET=re.compile(r'(?i)((?:password|session[_ ]?id|api[_ ]?key|authorization|registration_code)\s*[=:]\s*[\"\x27]?)([^\s,\"\x27}]+)')

def remember_secret(value):
    if isinstance(value,str) and len(value)>=8: KNOWN_SECRETS.add(value)

def scrub(value):
    if isinstance(value,dict):
        return {k:('[REDACTED]' if sensitive_key(k) else scrub(v)) for k,v in value.items()}
    if isinstance(value,list): return [scrub(x) for x in value]
    if isinstance(value,str):
        value=KEYPAT.sub('[REDACTED GROQ KEY]',value)
        value=LABELLED_SECRET.sub(lambda m:m.group(1)+'[REDACTED]',value)
        for secret in KNOWN_SECRETS: value=value.replace(secret,'[REDACTED]')
        return value
    return value

def sensitive_key(key):
    key=str(key).lower()
    if key == 'session': return True
    if key in ('input_tokens','output_tokens','known_input_tokens','known_output_tokens',
               'charged_tokens','token_bound','total_tokens','max_completion_tokens'):
        return False
    return any(s in key for s in SENSITIVE)

def record(event, *, agent='system', task_id=None, data=None, path='logs/events.jsonl'):
    p=Path(path); p.parent.mkdir(parents=True,exist_ok=True)
    item={'time_utc':datetime.now(timezone.utc).isoformat(), 'monotonic_seconds':time.monotonic(),
          'event':event,'agent':agent,'task_id':task_id,'data':scrub(data or {})}
    with p.open('a',encoding='utf-8') as f: f.write(json.dumps(item,ensure_ascii=False,default=str)+'\n')
    print(f'[EVENT] {item["time_utc"]} {agent} {event} task={task_id}')
    return item

if __name__=='__main__':
    record('demo.event', agent='planner', task_id='demo-001', data={'message':'test','api_key':'never-log-this'})
