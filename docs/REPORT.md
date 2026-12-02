# SpaceMolt Multi-Agent System — Partial Submission Report

Prepared for the FAST-NUCES Agentic AI Assignment 3. Submission scope: work completed as of **20 November 2026**.

| Group member | Student ID | Configured pilot |
|---|---|---|
| Fahid Imran | 23i-0061 | Muna_Fahid |
| Abdullah Qadri | 23i-0089 | Muna_Abdullah |

Group label: **MunaGroup**. The assigned numeric course group ID and individual contribution split were not provided; neither is inferred in this report.

## Submission status

**Pilot name update, 2 December 2026:** the group selected `Muna_Fahid` and `Muna_Abdullah` for registration. Earlier `MunaGroup_*` configuration names and historical connection records were not proof that those pilots had been created. New registration/account eligibility is still unverified. The same group budget directory is retained; no assessed ledger is reset by this naming update.

**2 December 2026 follow-up:** local connection checks still did not establish a successful live login. An optional manually started GitHub Windows workflow was added as a separate execution route. It restores prior cloud task/budget state, refuses to reset missing ledgers, uses repository secrets through the runner's OS vault, and produces downloadable state and submission artifacts. The owner must configure those secrets privately. Hosted live gameplay remains unverified. A later targeted offline run passed 45 tests; see `evidence/cloud_verification.json` and its captured transcript. Local read-only checks now also have a hard process-level timeout to stop SDK shutdown stalls.

This is a partial submission of the implemented system, runnable source, Windows launcher, pinned dependencies, architecture, deterministic baseline implementation and offline verification. Successful authenticated live gameplay, economic results and a measured baseline comparison have **not** been verified. Missing measurements are reported as unknown, not as observed zero values.

The configured public profiles are [Muna_Fahid](https://spacemolt.com/player/Muna_Fahid) and [Muna_Abdullah](https://spacemolt.com/player/Muna_Abdullah). These names were supplied by the group and differ from the PDF's AI26-Gxx-A/B naming convention. Instructor acceptance and fresh Nebula account eligibility have not been independently verified. The configuration's freshness confirmation is a user declaration, not proof from the game.

## Implemented design and strategy

The system uses a custom Python architecture with three substantive roles: strategic coordinator, resource acquisition and trading/logistics. Four independent A2A services provide mining and trading roles for the two pilots. The coordinator uses Groq to select a grounded role proposal and record a short rationale. Workers discover MCP schemas, authenticate using OS-vault credentials, consult live state and enforce role/safety constraints before an action.

The intended economic strategy is local mining supply missions followed by genuine exchange sales of surplus ore. Resource agents inspect missions and charted deposits, avoid known depleted deposits and account for cargo pressure. Trading agents inspect inventory and market observations and reserve held ore while missions are active. Combat, direct transfers, artificial trades and inter-system jumps are excluded from the implemented policy. Automatic purchases, refueling/repair and advanced mission chains are not implemented.

SQLite stores exact task/pilot/role identities, assignments, observations, outcomes, mission receipts, per-pilot locks and a dispatch outbox. Completed tasks return their saved result after restart. A mutation with a lost response stays uncertain and locked until audited reconciliation; it is not blindly replayed. Fresh state, schema checks and conservative local round-trip fuel checks constrain execution.

The group ledger reserves model requests/tokens and accounts assessed runtime. Limits are 300 model requests, 250,000 input/output tokens, two requests per rolling minute and eight aggregate assessed hours over the seven-calendar-day window. Provider retries are disabled. These are implemented local controls, not a tamper-proof proctor.

See `ARCHITECTURE.md` for the diagram and task flow, `AUDIT.md` for requirement mapping, and `DEMO.md` for the demonstration procedure.

## Verification completed

- Source parsing, dependency consistency and the instructor's local scoring/redaction self-tests passed in the recorded verification run.
- Separate OS services exchanged real A2A messages over loopback and recovered a completed synthetic task after a worker restart. The launcher also started and cleaned up four real worker services in local tests.
- Subsequent targeted tests covered nested error reporting, password redaction, bounded connection retry, credential-rejection handling, duplicate prevention, stale observations, uncertain outcomes, role/safety constraints and shared limits. The most recent targeted run passed **35 tests**.
- Game responses used in offline tests are explicitly synthetic. The test evidence is not evidence of live mining, sales or earned credits.

Recorded verification artifacts are under `evidence/`. The older complete-suite transcript and the later targeted verification record have distinct scopes and test counts.

## Live connection limitation and observed outcomes

Earlier live checks encountered intermittent HTTPS/TLS timeouts and login rejections. On 2 December 2026 the group successfully registered Muna_Fahid and Muna_Abdullah, and authenticated MCP checks passed for both with Nebula empire, 250 starting credits each, and intact Prospect ships. The previous MunaGroup_* identities were replaced with these actual pilots. Passwords remain in the OS credential vault.

The live MCP server returned rendered text for status/ship and JSON for inspect. A strict adapter now recognizes the observed status headers and numerical ship fields while retaining original text. Unknown fields still block applicable actions. Live discovery lists actions in descriptions rather than action enums; capability checks support both contracts. All four independent A2A role assessments succeeded. The first Groq request exceeded its observed 8000-token/minute allowance; planning context is now explicitly bounded to 7000 UTF-8 bytes plus output/framing allowance. A productive assessed operation is not claimed without a saved server receipt.

The ZIP includes successful read-only checks as `evidence/connection_check.json`, historical sanitized failure diagnostics as `evidence/connection_error.json`, actual role/run events, and `evidence/RUN_SUMMARY.md`. A subsequent one-decision retry again stopped on an MCP ConnectTimeout during assessment, before any mutation. Successful registration/login does not prove reliable continuous connectivity. No gameplay receipt or successful live planning response is claimed. Assessed session time and the rejected provider request remain in the shared ledger; do not reset it.

| Required live evidence | Status at submission |
|---|---|
| Authenticated MCP gameplay and productive state change | Not verified |
| Credits earned/spent, ore mined and distance traveled | Not verified |
| Systems explored | Not verified |
| Genuine trade or verified exchange sale | No verified receipt supplied |
| Competition marks | Not claimed |
| Live worker failure/restart demonstration | Not performed; offline synthetic recovery tested |
| Individual technical defense | Not performed as part of this preparation |

## Baseline comparison

`baseline.py` implements a deterministic single-process policy using the same MCP adapter, role proposals, persistence and safety checks. It chooses the highest-priority proposal without an LLM or A2A. This provides the baseline implementation required for comparison.

No controlled live baseline/MAS measurements were completed. Therefore this submission claims no measured performance advantage. A valid later experiment requires separate practice pilots, comparable initial conditions, equal elapsed time and recorded counter deltas, with market differences acknowledged. Assessed pilot totals must not be represented as controlled practice measurements.

## Limitations and assistance disclosure

The remaining gaps are live response compatibility, verified account eligibility and counters, genuine sale evidence, measured baseline comparison and the live individual defense. The provided source and local tests cannot substitute for these requirements. Unknown safety fields intentionally block relevant actions until verified against the live contract.

AI assistance disclosure: OpenAI Codex assisted with reviewing the supplied PDF/starter, revising Python code, developing tests, diagnosing connection failures and drafting documentation. The group members must understand and explain the submitted code. No individual division of work or unobserved game results has been invented.

References: supplied `SpaceMolt_MAS_Assignment_Seven_Day_a3.pdf`; official [API reference](https://spacemolt.com/api.md), [mining](https://spacemolt.com/docs/guides/miner), [trading](https://spacemolt.com/docs/guides/trader) and [fuel](https://spacemolt.com/docs/guides/fuel) guides.
