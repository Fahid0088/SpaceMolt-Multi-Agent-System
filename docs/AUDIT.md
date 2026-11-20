# Review against the supplied PDF

| PDF requirement | Implementation/evidence | Remaining real-world work |
|---|---|---|
| Exactly two students/fresh Nebula group pilots | Two supplied identities configured; freshness confirmation and live username/empire checks retained; nonstandard naming explicitly disclosed | User's MunaGroup_Fahid/MunaGroup_Abdullah names differ from PDF. Confirm instructor acceptance, account eligibility and student/group details |
| Three substantive roles; independent A2A | Coordinator plus resource/trading policies; four worker processes; real local A2A test | Show useful live role decisions during assessed run |
| Authenticated MCP v2 gameplay | Initialization, paginated discovery, schema validation, credential vault login, query/action/after-state path | Validate current server schemas and demonstrate authenticated productive action; network connection failed here |
| LLM autonomy | Groq selects among grounded role proposals, supplies rationale; no per-action human approval | Configure private key and verify useful live allocation |
| Durable memory and recovery | SQLite jobs, exact payload fingerprints, observations, mission receipts, pilot locks, outbox | Live interruption/restart demonstration and any necessary audited reconciliation |
| Timeouts, stale plans, invalid parameters, expired sessions, missing workers | Read retries and read reauth; mutation uncertainty lock; age/schema checks; durable redelivery | Test current live response compatibility on practice pilots |
| Observability and secret safety | Timestamps, initiating role/pilot, transport/application IDs, MCP args/responses, rationale, recovery logs | Export actual assessed sanitized events and sale evidence |
| Shared budget/runtime | Transactional conservative reservations, no SDK retries, 300 requests, 250k tokens, rolling 2/min, eight hours, seven calendar days | Use one group assessed ledger and include any assessed calls from other tools honestly |
| Deterministic baseline comparison | Runnable single-process policy with same safety adapter, no LLM/A2A | Run comparable practice experiments and record counter deltas |
| Source, pinned requirements, Windows README/config | Runnable source, direct/full dependency pins, public example config, five-terminal commands | Verify install and live operation on submission machine |
| Architecture/report/logs/public URLs ZIP | Diagram, report, demo, local evidence, safe ZIP builder | Fill real outcomes, baseline results, student details and actual profile URLs |
| Individual defense and AI disclosure | Preparation guide and explicit disclosure in report | Both students explain final code and demonstrate a requested behavior change |

The earlier solution is preserved in `docs/*.before_review.txt` for local review and excluded from submission. It acted largely as a role-allowlisted action executor, parsed A2A replies as truncated strings, used a fragile local-travel fuel check, lacked an automated runtime gate and conservative token reservations, and provided a read-only task-list baseline example. The revised implementation addresses those code gaps; it does not claim that offline tests satisfy live requirements.
