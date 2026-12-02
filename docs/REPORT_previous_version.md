# SpaceMolt Multi-Agent System ? Partial Submission Report

Corrected on **2 December 2026** after auditing saved run artifacts. Current public SpaceMolt profiles were not independently checked in this audit.

| Group member | Student ID | Configured pilot |
|---|---|---|
| Fahid Imran | 23i-0061 | Muna_Fahid |
| Abdullah Qadri | 23i-0089 | Muna_Abdullah |

Group label: **MunaGroup**. The assigned course group number and contribution split have not been supplied. The configured names differ from the assignment's AI26-Gxx-A/B convention; instructor acceptance is unverified.

## Results and correction

**No productive economic result has been demonstrated.** There are no saved mining, filled-sale or mission-reward receipts, and no controlled baseline comparison supporting earned credits or improved performance. Missing game counters are **unknown**, not measured zero values.

**Synthetic game responses were used in offline software tests.** Successful logins, sales, `mcp.confirmed` and `task.completed` messages in those verification transcripts describe fixtures. They are not SpaceMolt gameplay receipts. Real loopback A2A communication in a test establishes local inter-process behavior only.

The previous report mixed earlier connection failures with later saved successes, called 250-credit balances "starting credits" without registration receipts, and said no successful planning response or gameplay receipt existed. Those claims were too broad or outdated. The packaged summary also used an older event-log snapshot. This revision replaces those statements with the limited observations below. Saved artifacts have not been independently authenticated against the live server by this audit.

## Evidence from the saved run

The source is `runs/muna_group/events.jsonl`; its sanitized export is `evidence/run_events.jsonl`. `evidence/RESULTS_AUDIT.json` identifies the snapshot, source digest, counts and receipt reference.

- Saved read-only checks in `evidence/connection_check.json` show both configured pilots in Nebula with 250-credit balances, Prospect ships, hull 95/95 and empty cargo. These are account-state observations, not earned-credit measurements. Account registration history and fresh-account eligibility are not independently established.
- The run log records authentication and role assessments. Completing assessments means reading state and producing proposals; it does not establish mining or trading.
- One model usage record reports 1,350 input and 161 output tokens, followed by an undock proposal for Muna_Fahid. Another reservation has unknown provider usage and remains conservatively charged.
- A saved MCP response at **2026-12-02 10:04:12.766866 UTC (15:04:12 Pakistan time)** records `undock` with `location.docked_at: null`. One `mcp.confirmed` event follows for task `cc6b8cd1-2ff7-4d21-8ec9-0d575c1fbe69`. The later saved Fahid status at 10:08:14 UTC still shows 250 credits and empty cargo, without a docked-at line. This supports one recorded undocking action, not ore extraction, a sale, a reward or increased public counters.
- The audited log ends at **10:08:16.932413 UTC** during another assessment. Five run starts and four run stops exist; the budget ledger contains an open fifth session. Its eventual outcome and final duration are unknown. This audit does not close or reset it.

The last completed session's saved accounting summary reports two model reservations, 47,716 conservatively charged tokens, one call with unknown usage, and approximately 294.58 accumulated seconds for completed sessions. A newly exported usage snapshot may include time for the open session. That elapsed time is not verified productive runtime or a final session duration.

| Required outcome | Evidence-supported status |
|---|---|
| Read-only account state | Present in saved MCP artifacts; current public profiles unverified |
| State-changing action | One saved undock receipt for Muna_Fahid |
| Credits earned/spent and ore mined | Unknown; no economic outcome receipt |
| Completed trades or exchange items sold | Unknown; no filled-sale receipt |
| Distance traveled and systems explored | Unknown; no verified counter deltas |
| Competition marks | Not claimed |
| Live worker failure/restart | Not demonstrated; synthetic recovery tests only |
| Baseline advantage | Not measured |

There is no evidence here of economic gains that should appear on SpaceMolt. The saved balance alone cannot establish lifetime earnings or profit. This audit does not diagnose public-profile synchronization.

## Implemented design and intended strategy

The Python implementation provides a strategic coordinator and four independent A2A services: mining and trading roles for each pilot. Groq selects grounded worker proposals. Workers discover MCP schemas, use OS-vault credentials, read observations and apply role/safety checks. SQLite stores tasks, assignments, observations, outcomes, mission receipts, locks and an outbox. Uncertain mutations remain blocked for reconciliation rather than being blindly replayed.

The intended strategy is mining supply missions and exchange sales of surplus ore. This is a proposed policy, not an achieved result. Combat, direct transfers, artificial trades and inter-system jumps are excluded by policy. Automatic purchases, repair/refueling and advanced mission chains are not implemented. Local model/runtime budget controls are not independent proof of provider usage or course compliance.

See `ARCHITECTURE.md`, `AUDIT.md` and `DEMO.md` for implementation and planned demonstrations. A demonstration procedure does not establish that it occurred.

## Offline verification

Historical artifacts report a 62-test suite in `evidence/local_verification.txt`, a separate 35-test targeted record, a 45-test cloud-runner/diagnostics record, and a 55-test adapter-related transcript. These are separate scopes, not counts to add together. **The file named `live_adapter_verification.txt` is an offline test transcript**, despite its name; its logins and sales are synthetic fixtures. These tests do not establish hosted GitHub execution or live economic success. This correction did not rerun gameplay or consume model requests.

## Baseline, limitations and assistance

`baseline.py` implements a deterministic single-process policy without the LLM/A2A coordinator. No controlled live baseline/MAS comparison is available, so no performance advantage is claimed. A valid comparison requires separate practice pilots, comparable starting conditions, equal measured durations and observed counter deltas.

This remains a partial submission. Outstanding requirements include current public counters, account eligibility, instructor acceptance of pilot names, genuine economic receipts, measured baseline results and individual live defense. Source run logs and budget ledgers have been preserved.

OpenAI Codex assisted with implementation, tests, troubleshooting, documentation and this evidence correction. Synthetic tests are disclosed above. Group members must understand and explain the submitted code; no individual contribution split is inferred.
