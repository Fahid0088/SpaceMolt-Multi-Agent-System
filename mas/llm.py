"""Multi-provider LLM router (Groq keys/models + local Ollama) with one shared budget.

Providers come from llm_providers.json, tried top to bottom. A provider that fails
(429 rate limit, quota, removed model, timeout, bad JSON) is cooled down and the next
one is used. Every request - successful or not - is written to the SQLite ledger and
counts toward the assignment caps (300 requests, 250k tokens, 2 per rolling minute).
"""
import asyncio
import json
import os
import re
import time

import httpx

from mas import ROOT
from mas.log import log, remember_secret

GROQ_URL = 'https://api.groq.com/openai/v1/chat/completions'


class BudgetExhausted(RuntimeError):
    pass


def _groq_key(entry):
    key = (entry.get('api_key') or '').strip()
    if key and not key.startswith('PASTE_'):
        return key
    key = os.environ.get('GROQ_API_KEY')
    if key:
        return key
    try:
        import keyring
        return keyring.get_password('spacemolt-mas', 'groq-api-key')
    except Exception:
        return None


def load_providers(path=None):
    path = path or ROOT / 'llm_providers.json'
    data = json.loads(open(path, encoding='utf-8-sig').read())
    out = []
    for entry in data.get('providers', []):
        if not entry.get('enabled', True):
            continue
        if entry['type'] == 'groq':
            key = _groq_key(entry)
            if not key:
                continue
            remember_secret(key)
            out.append({**entry, 'api_key': key})
        elif entry['type'] == 'ollama':
            out.append({**entry, 'base_url': entry.get('base_url', 'http://127.0.0.1:11434')})
    return out


def parse_json(text):
    text = re.sub(r'<think>.*?</think>', '', text or '', flags=re.S).strip()
    try:
        return json.loads(text)
    except ValueError:
        match = re.search(r'\{.*\}', text, re.S)
        if match:
            return json.loads(match.group(0))
        raise


class LLMRouter:
    def __init__(self, store, limits, prior=None):
        self.store, self.limits = store, limits
        self.prior = prior or {'requests': 0, 'tokens': 0}
        self.providers = load_providers()
        self.cooldown = {}      # provider name -> unix time when usable again
        self.dead = set()       # providers that returned permanent errors
        self.lock = asyncio.Lock()

    def usage(self):
        u = self.store.llm_usage()
        u['requests_total'] = u['requests'] + self.prior.get('requests', 0)
        u['tokens_total'] = u['input_tokens'] + u['output_tokens'] + self.prior.get('tokens', 0)
        return u

    async def _respect_budget(self, est_tokens):
        """Block until the rolling 2-requests/minute window allows a call; fail on hard caps."""
        while True:
            u = self.usage()
            if u['requests_total'] >= self.limits['max_llm_requests']:
                raise BudgetExhausted('LLM request cap reached')
            if u['tokens_total'] + est_tokens > self.limits['max_llm_tokens']:
                raise BudgetExhausted('LLM token cap reached')
            recent = u['recent_times']
            if len(recent) < self.limits['llm_requests_per_minute']:
                return
            wait = 60.5 - (time.time() - recent[0])
            log('budget.rate_wait', 'llm', console=f'waiting {wait:.0f}s (max {self.limits["llm_requests_per_minute"]} LLM requests/minute)',
                seconds=round(wait, 1))
            await asyncio.sleep(max(1, wait))

    async def _call(self, p, messages, max_tokens):
        async with httpx.AsyncClient(timeout=60) as http:
            if p['type'] == 'groq':
                body = {'model': p['model'], 'messages': messages, 'temperature': 0.1,
                        'max_completion_tokens': max_tokens, 'response_format': {'type': 'json_object'}}
                if p['model'].startswith('openai/gpt-oss'):
                    body['reasoning_effort'] = 'low'
                r = await http.post(GROQ_URL, json=body, headers={'Authorization': 'Bearer ' + p['api_key']})
                if r.status_code != 200:
                    raise RuntimeError(f'HTTP {r.status_code}: {r.text[:200]}')
                d = r.json()
                usage = d.get('usage') or {}
                return d['choices'][0]['message']['content'], usage.get('prompt_tokens', 0), usage.get('completion_tokens', 0)
            body = {'model': p['model'], 'messages': messages, 'stream': False, 'format': 'json',
                    'options': {'temperature': 0.1, 'num_predict': max_tokens}}
            r = await http.post(p['base_url'].rstrip('/') + '/api/chat', json=body, timeout=180)
            if r.status_code != 200:
                raise RuntimeError(f'HTTP {r.status_code}: {r.text[:200]}')
            d = r.json()
            return d['message']['content'], d.get('prompt_eval_count', 0), d.get('eval_count', 0)

    async def decide(self, system, user, purpose, validator, max_tokens=700):
        """Return (parsed_json, provider_name) or (None, reason) if every provider failed."""
        est = (len(system) + len(user)) // 3 + max_tokens
        messages = [{'role': 'system', 'content': system}, {'role': 'user', 'content': user}]
        async with self.lock:                      # one LLM request at a time across both pilots
            last_error = 'no providers configured'
            for p in self.providers:
                if p['name'] in self.dead or self.cooldown.get(p['name'], 0) > time.time():
                    continue
                await self._respect_budget(est)
                started = time.time()
                recorded = False
                try:
                    text, tin, tout = await self._call(p, messages, max_tokens)
                    self.store.record_llm(p['name'], p['model'], purpose, tin, tout, True)
                    recorded = True
                    choice = parse_json(text)
                    problem = validator(choice)
                    log('llm.response', 'llm', console=f'{p["name"]} ({p["model"]}) in={tin} out={tout} {time.time()-started:.1f}s'
                        + (f' INVALID: {problem}' if problem else ''), provider=p['name'], model=p['model'],
                        purpose=purpose, input_tokens=tin, output_tokens=tout, invalid=problem)
                    if problem:
                        last_error = f'{p["name"]}: invalid choice ({problem})'
                        continue
                    return choice, p['name'] + ':' + p['model']
                except BudgetExhausted:
                    raise
                except Exception as exc:  # network, HTTP, JSON
                    msg = str(exc)[:300]
                    # A failed request still counts as one request (conservative accounting).
                    if not recorded:
                        self.store.record_llm(p['name'], p['model'], purpose, 0, 0, False, msg)
                    last_error = f'{p["name"]}: {msg}'
                    permanent = any(s in msg for s in ('HTTP 401', 'HTTP 403', 'HTTP 404', 'model_not_found', 'decommissioned'))
                    if permanent:
                        self.dead.add(p['name'])
                    else:
                        self.cooldown[p['name']] = time.time() + (120 if 'HTTP 429' in msg else 30)
                    log('llm.provider_failed', 'llm', console=f'{p["name"]} failed -> trying next provider: {msg[:120]}',
                        provider=p['name'], model=p['model'], error=msg, permanent=permanent)
            return None, last_error
