# Architecture: SpaceMolt multi-agent enterprise (final)

```mermaid
flowchart LR
    subgraph P1["Process 1: Coordinator / Planner"]
        C[Per-pilot planning loops<br/>Muna_Fahid / Muna_Abdullah]
        O[Option builder<br/>deterministic safety layer]
        L[LLM router<br/>Groq x N keys/models -> Ollama -> rule fallback]
        C --> O --> L --> C
    end
    subgraph P2["Process 2: Mining agent (A2A :9101)"]
        M[mining_run skill]
    end
    subgraph P3["Process 3: Trading / logistics agent (A2A :9102)"]
        T[observe, accept_missions, complete_missions,<br/>market_buy, sell_cargo, explore_jump, dock,<br/>refuel, buy_equipment]
    end
    C -- "A2A task (JSON-RPC, task_id)" --> M
    C -- "A2A task (JSON-RPC, task_id)" --> T
    M -- "result + fresh snapshot" --> C
    T -- "result + fresh snapshot" --> C
    M -- "MCP v2: login, list_tools, mine, travel, dock ..." --> G[(SpaceMolt game server<br/>game.spacemolt.com/mcp/v2)]
    T -- "MCP v2: get_missions, accept, sell, buy, jump ..." --> G
    DB[(SQLite runs/final/mas_state.sqlite3<br/>tasks | steps | facts | missions | llm_calls | sessions)]
    C <--> DB
    M <--> DB
    T <--> DB
    LOG[[runs/final/events.jsonl<br/>sanitized event log]]
    C --> LOG
    M --> LOG
    T --> LOG
```

## Roles

| Agent | Process | Decides | Executes |
|---|---|---|---|
| **Coordinator / planner** | `run_mas.py coordinator` | *What* each pilot does next. The LLM picks one option and its parameters, with a written rationale. | Only A2A delegation. It never calls the game. |
| **Mining agent** | `run_mas.py worker --role mining` | Nothing strategic. It validates and executes. | `mining_run`: undock, travel to a deposit, read the deposit table, mine until the target or cargo limit is reached, return and dock. |
| **Trading / logistics agent** | `run_mas.py worker --role trading` | Nothing strategic. | Observation, missions, exchange buys and sells, jumps, docking, refuelling, equipment purchase. |

One worker process serves its role for **both** pilots, using one persistent authenticated MCP session per pilot. The coordinator runs one planning loop per pilot concurrently, so both pilots act in parallel.

## Task flow (one decision)

1. **Observe.** The coordinator sends `observe` over A2A to the trading agent. It returns a fresh snapshot: status, cargo, POI, system, active missions with live progress, the mission board and the market.
2. **Build options (deterministic).** `build_options()` lists only actions that are valid in that snapshot, for example:
   - `sell_cargo` only for items with a live bid;
   - `explore_jump` only if the pilot has a jump left;
   - `complete_missions` only when progress shows n/n;
   - `buy_equipment` only when an observed deposit needs equipment the ship lacks and the price fits the budget;
   - belts already observed as depleted are excluded.
3. **Plan (LLM).** The LLM receives the objective, team progress, the teammate's progress, the compact state, recent tasks and the options. It returns `{kind, params, rationale}`, and `validate_choice()` checks it against the options. If it is invalid, the next provider is tried. If every provider fails, the rule policy (`fallback_choice`, also used by the baseline) decides.
4. **Delegate.** The coordinator writes the task to SQLite (`dispatched`), then sends it over A2A to the role agent with a stable `task_id`.
5. **Execute.** The worker re-reads live state, re-checks preconditions (docked, cargo, hull, fuel, adjacency, jump cap, price and spend guards), then runs the MCP calls. Each one is checked against the discovered tool schema. Non-repeatable mutations are wrapped in `once()`, so a step is recorded `sent`, then `ok` or `error`.
6. **Report.** The worker returns the game-confirmed result plus a fresh snapshot, and the coordinator plans the next step from that evidence. A failed task triggers a re-observation (stale plans are never reused).

## MCP v2 usage

- Connection, `initialize`, `list_tools` (schema discovery of the 10 tools), and `spacemolt_auth login` with the password from Windows Credential Manager.
- Every call is validated against the discovered JSON schema before sending (`Pilot.schema_check`).
- Queries are retried. Mutations are **never** blindly retried after a timeout; their outcome is reconciled from live state (`recovery.reconcile`, `recovery.jump_uncertain`, `recovery.travel_uncertain`).
- Server rate limiting (HTTP 429 / JSON-RPC -32603) is handled three ways: a cross-process request throttle (`mcp_throttle.sqlite3`), back-off, and session renewal.

## Memory and reliability (SQLite, shared by all processes)

| Table | Purpose |
|---|---|
| `tasks` | Every A2A task: pilot, role, kind, params, rationale, delegated_by, status, result |
| `steps` | Every non-repeatable mutation inside a task (`accept:<id>`, `buy:<item>:<qty>`, `sell:<item>:<qty>`, `jump:<system>`, `install:<module>`): `sent` / `ok` / `error` |
| `facts` | Observations: belt deposits and remaining stock, unworkable POIs and the equipment they need, systems visited, jumps used, team counters, installed equipment |
| `missions` | Completed missions per pilot (never turned in twice) |
| `llm_calls` | Every LLM request: provider, model, tokens, ok/error (the budget ledger) |
| `sessions` | Assessed run start and stop times (8-hour cap) |

Failure handling demonstrated in the live logs:

| Situation | What the system does |
|---|---|
| Worker killed or restarted | The coordinator keeps the task and retries with the same id. The worker resumes from the step ledger (`recovery.resume`). |
| Coordinator restarted | Open tasks are re-sent with the same id first (`recovery.resend_open_task`). |
| Duplicate delivery | The stored result is returned (`task.duplicate_recovered`). |
| Lost reply after `jump` | The jump is counted **before** sending, and arrival is verified from `get_system`. |
| Stale observation | Plans older than `observation_max_age_seconds` are re-observed. Every worker re-reads state before acting. |
| Invalid LLM output | The next provider is tried, then the deterministic fallback. |
| Expired or dead MCP session | Re-login (`recovery.reauthenticate`) or session renewal (`recovery.reconnect`). |
| Depleted deposit / missing equipment | Recorded as a fact. The planner stops choosing that POI and is offered relocation or equipment instead. |

## Observability

Every event in `runs/final/events.jsonl` has `time_utc`, `event`, `agent` (for example `mining-agent:Muna_Fahid`), the A2A `task_id`, and sanitized data: MCP action and arguments, server response, error code, rationale, LLM provider and tokens, and recovery actions. The console prints one readable line per event.

## Why these design choices

- **The LLM plans tasks, not single keystrokes.** One LLM call per game action would exceed 2 requests/minute and waste the 300-request budget. One call per task (a full mining run, a set of mission acceptances) keeps the whole run within about 60 requests.
- **Deterministic safety layer.** The LLM can only choose among options that are valid now, and its parameters are clipped by `validate_choice`. It cannot invent items, systems or quantities.
- **Equipment purchase as an option.** Live data showed that every asteroid belt within one jump had been mined out by other players. The only rich deposit was an ice field, so the planner was given (and chose) the option to buy an Ice Harvester I.
