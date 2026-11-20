# Architecture and task flow

```mermaid
flowchart TD
    Goal[Mission objective and safety configuration] --> C[Coordinator process]
    C --> L[Groq bounded JSON allocation]
    L --> C
    C -- A2A assess / execute --> AM[Pilot A resource service]
    C -- A2A assess / execute --> AT[Pilot A trading service]
    C -- A2A assess / execute --> BM[Pilot B resource service]
    C -- A2A assess / execute --> BT[Pilot B trading service]
    AM & AT & BM & BT -- authenticated MCP v2 --> G[Official SpaceMolt server]
    G -- typed observations / outcomes --> AM & AT & BM & BT
    C & AM & AT & BM & BT --> D[(Shared SQLite memory and budgets)]
    C & AM & AT & BM & BT --> E[Sanitized JSONL evidence]
    V[OS credential vault] --> C & AM & AT & BM & BT
```

The three substantive roles are coordinator, resource acquisition and trading/logistics. There are five OS processes: four role/pilot services and one coordinator. Independent services discover Agent Cards and exchange actual A2A messages and structured artifacts using A2A SDK 1.3.0. The application task ID is durable; A2A's transport task ID is separately logged. The SDK task store can be in memory because application payloads/outcomes and the dispatch outbox are stored in SQLite.

1. Coordinator persists an `assess` dispatch before sending it. The resource service queries its pilot, cargo, system, deposit and mission board. The trading service also queries the local exchange when docked. Each builds its own eligible proposals and facts.
2. The coordinator supplies those assessments, recent outcomes and the group objective to one bounded LLM allocation request. The response selects a candidate ID and economic rationale; it cannot invent an action or arguments.
3. Coordinator persists an `execute` dispatch referencing the completed role assessment and its proposal index. The worker checks its pilot, payload fingerprint, observation age, current action schema, fresh ship status and safety limits.
4. The worker records a `started` job and holds a transactionally claimed per-pilot lock before any game work. It authenticates through MCP and sends one action, then commits the sanitized response before querying the after-state. A failed follow-up observation cannot erase the action receipt.
5. A completed request is served from memory on duplicate delivery. An explicit game rejection releases the pilot. A lost response after a mutation keeps its lock until audited reconciliation; the system does not promise exactly-once execution from an external server without transaction IDs.

`enterprise/game.py` initializes MCP, discovers all tool pages, validates JSON schemas and handles read-only reauthentication/retries. Mutations never auto-retry. Local movement uses official fuel physics with verified module penalties and conservative bounds; inter-system navigation is disabled. Unknown safety fields block actions. `enterprise/memory.py` stores jobs, observations, mission receipts, locks and the coordinator outbox. `enterprise/limits.py` transactionally reserves group model usage and accounts assessed runtime. `enterprise/policy.py` contains deterministic role proposal generation; useful fleet allocation and recovery prioritization remain LLM decisions.

The baseline calls the same adapter/role policy in one process, choosing its fixed priority maximum. It has no model calls and no A2A. Comparable practice measurements isolate the benefit or cost of the coordinator's allocation, rather than comparing different safety rules.
