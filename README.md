# SpaceMolt Autonomous Enterprise: final multi-agent system

**Group:** Fahid Imran (23i-0061) and Abdullah Qadri (23i-0089)
**Pilots (Nebula):** [Muna_Fahid](https://spacemolt.com/player/Muna_Fahid) and [Muna_Abdullah](https://spacemolt.com/player/Muna_Abdullah)

This is the final, live-tested system. It played the real game on 2 December 2026. Real results and evidence are in [docs/REPORT.md](docs/REPORT.md); the design is in [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).
The earlier attempt (`mas_solution.py`, `enterprise/`, `run_assignment.py`) is kept for history only. It never got past one `undock`. Its README is in `docs/README_previous_version.md`.

---

## 1. Run it (Windows)

Double-click **`RUN_MAS.cmd`**, or in PowerShell from this folder:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe run_mas.py run
```

`run` starts **three independent processes**:

| Process | Role | A2A endpoint |
|---|---|---|
| `run_mas.py worker --role mining` | Mining agent | `http://127.0.0.1:9101` |
| `run_mas.py worker --role trading` | Trading / logistics agent | `http://127.0.0.1:9102` |
| `run_mas.py coordinator` (in the `run` process) | Coordinator / planner (LLM) | A2A client |

Press **Ctrl+C** to stop. Unfinished tasks are resumed with the **same task id** on the next start.

Other commands:

```powershell
.\.venv\Scripts\python.exe run_mas.py status        # team progress, LLM budget, task table (no game or LLM calls)
.\.venv\Scripts\python.exe run_mas.py providers     # which LLM providers are configured
.\.venv\Scripts\python.exe run_mas.py worker --role mining    # one worker only (restart demo)
.\.venv\Scripts\python.exe run_mas.py coordinator             # coordinator only (workers already running)
.\.venv\Scripts\python.exe baseline_single_agent.py --pilot PRACTICE_PILOT --decisions 12   # baseline
.\.venv\Scripts\python.exe baseline_single_agent.py --pilot Muna_Fahid --dry-run             # safe: decides, does not act
```

### Restart demo for the TA (forced failure)

1. Start the three processes separately in three terminals: `worker --role mining`, `worker --role trading`, `coordinator`.
2. While a mining run is in progress, close the **mining** terminal (Ctrl+C).
3. The coordinator logs `recovery.worker_unavailable … task kept, retry n/12`.
4. Start `worker --role mining` again. The coordinator re-sends the **same task id**. The worker logs `recovery.resume … resuming from step ledger` and carries on from live game state.
5. A finished task that is sent again returns `task.duplicate_recovered` (no replay). An interrupted sale or buy is checked against live cargo (`recovery.reconcile`) instead of being sent twice.

---

## 2. Credentials (never in files that get submitted)

| Secret | Where it lives |
|---|---|
| Pilot passwords | Windows Credential Manager, service `spacemolt-course-test` (saved by `examples\pilot_setup.py`) |
| Groq key(s) | `llm_providers.json` (git-ignored, excluded from the ZIP), or the `GROQ_API_KEY` env var, or Credential Manager `spacemolt-mas/groq-api-key` |

All logs pass through a redactor (`scripts/evidence.py`). Passwords, session ids and `gsk_` keys never reach `events.jsonl`.

## 3. LLM providers: `llm_providers.json`

Add up to 5 Groq keys/models and any local Ollama models. They are tried **top to bottom**. A provider that rate-limits, fails or returns invalid JSON is cooled down and the next one is used. If every provider fails, a deterministic rule policy decides, and the log says so (`decision.fallback`).

```json
{"providers": [
  {"name": "groq-1", "type": "groq",   "model": "openai/gpt-oss-120b", "api_key": "", "enabled": true},
  {"name": "groq-2", "type": "groq",   "model": "openai/gpt-oss-20b",  "api_key": "gsk_...second key...", "enabled": true},
  {"name": "groq-3", "type": "groq",   "model": "qwen/qwen3.8-27b",    "api_key": "", "enabled": true},
  {"name": "ollama-qwen7b", "type": "ollama", "model": "qwen2.5:7b", "base_url": "http://127.0.0.1:11434", "enabled": true}
]}
```

An empty `api_key` means "use `GROQ_API_KEY`, else the key saved in Credential Manager". `llm_providers.example.json` is the shareable template.

**One shared budget across all providers** (enforced in `mas/llm.py`, ledger in SQLite): 300 requests, 250,000 tokens, 2 requests per rolling minute. Earlier assessed usage is counted too (`prior_assessed_usage` in `mas_config.json`).

## 4. Configuration: `mas_config.json`

Pilots, worker ports, the mission objective and the safety limits: max runtime, max decisions, spend cap, max unit buy price, **one jump per pilot**, minimum hull and fuel fractions, max mines per run, and maximum observation age.

## 5. Files

```
run_mas.py                 entry point (run / worker / coordinator / status / providers)
mas/coordinator.py         planner: options from fresh state -> LLM choice -> validation -> A2A delegation
mas/worker.py              A2A role agent (mining | trading), idempotent task handling, session pool
mas/skills.py              what each role does in the game (mining_run, accept/complete missions, buy, sell, jump, dock, buy_equipment)
mas/mcp_client.py          authenticated MCP v2 session, schema validation, retries, cross-process throttle, parsers
mas/llm.py                 multi-provider router (Groq + Ollama) with the shared budget
mas/store.py               SQLite memory: tasks, steps, facts, missions, llm_calls, sessions
mas/a2a_io.py              A2A agent cards, JSON-RPC server/client (a2a-sdk)
mas/log.py                 JSONL + console observability
baseline_single_agent.py   single-process, no-LLM, no-A2A baseline
runs/final/                events.jsonl, mas_state.sqlite3, console logs of the live runs
```
