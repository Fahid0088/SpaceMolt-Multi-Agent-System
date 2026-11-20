# Live TA demonstration and individual preparation

Before the demo, verify the two fresh group-named Nebula pilots, their exact public URLs and the real sale/mission receipts. Complete `REPORT.md` with actual outcomes and baseline measurements. Start all services using the same assessed config and group ledger. Bring the source and sanitized logs; the public profile pages must be live.

1. Open both `https://spacemolt.com/player/<exact-username>` pages. Explain the combined six counters and show genuine trade/exchange-sale evidence. Distinguish lifetime earned from profit; do not double-count sales.
2. Explain the diagram in `ARCHITECTURE.md`. Identify the coordinator, resource and trading roles, their independent processes, the Agent Cards, A2A messages and SQLite memory.
3. Run one coordinator cycle. Show `a2a.dispatch`, independent role analyses, LLM rationale, proposal selection, `mcp.initialized`, authenticated queries, schema validation, `decision.execute` and the real server response/after-state. Use a productive safe action confirmed by the game, rather than only a status query.
4. Show `status` and explain aggregate requests, known vs reserved tokens, runtime and rate waits. Explain why automatic provider retries are disabled and how an unknown outcome remains charged.
5. Interrupt a worker after a **completed** action, restart it, and use `replay` with the actual completed application task ID. Show the same persisted result and `task.duplicate_recovered`; verify the game action was not repeated.
6. Explain the more difficult failure: if a worker dies after sending a mutation, a lost response does not prove it failed. The pilot stays locked. Stop all processes, inspect authoritative state, reconcile with documented evidence, and restart. Never demonstrate recovery by blindly retrying a sale.
7. Show the measured deterministic baseline comparison and explain whether the MAS helped in those conditions. Be candid if it did not. Explain the influence of market state and observation overhead.

Each student should independently be able to trace `mas_solution.py -> enterprise/coordinator.py -> enterprise/agents.py -> enterprise/game.py`, explain SQL locking/outbox recovery, alter a safety limit, identify an MCP schema constraint, and justify an actual economic choice from the logs. Explain that role policies are deterministic but fleet allocation uses an LLM. Know the limits of the synthetic tests and the difference between a server acknowledgement, an actual fill and a public statistic.
