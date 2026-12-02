# SpaceMolt multi-agent enterprise

**Group members:** Fahid Imran (**23i-0061**) and Abdullah Qadri (**23i-0089**).

**Partial academic submission:** this repository contains the completed implementation, documentation and offline verification. Authenticated live gameplay, competition counters and measured baseline results remain unverified because MCP connection/login checks did not complete successfully. See [the submitted report](docs/REPORT.md) for the exact scope and limitations. The assigned course group number and individual contribution split were not provided.

**For your configured MunaGroup pilots:** double-click `RUN_ASSIGNMENT.cmd` and follow [QUICK_START.md](QUICK_START.md). One menu handles private setup, connection checks, all four worker processes, the coordinator, baseline and submission ZIP. The detailed commands below remain available.

**2 December 2026 update:** a manual GitHub Actions workflow is also supplied for testing execution from GitHub's Windows network when local TLS/MCP connections fail. Add the three repository secrets described in `QUICK_START.md`, run **check**, then **one-decision** only after check passes. Hosted live gameplay remains unverified until that workflow succeeds. The workflow restores and preserves the group task/budget ledger; it does not automatically run on a push or upload your local credential vault.

Implementation for the five-page FAST-NUCES seven-day assignment. Start here; the instructor's `README_START_HERE.md` remains available for its original setup demonstrations.

The coordinator uses Groq to choose between proposals made by independent resource and trading agents. Four A2A services control two pilots, using authenticated MCP gameplay. SQLite stores observations, tasks, assignments, outcomes, completed mission receipts, a dispatch outbox and shared limits. This folder includes a deterministic baseline, regression tests, architecture, report, demo instructions and a ZIP builder.

**Current status:** local tests pass; authenticated live gameplay and competition results have not been verified. Connections to the official game MCP endpoint failed in this environment, including a retry outside the network sandbox. No accounts were registered and no live economic results were generated during this implementation. Read `docs/REPORT.md` and complete its real-results sections after running on your own pilots.

## Install on Windows PowerShell

Run from this folder using Python 3.11+; this installed environment was checked using Python 3.12.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m pip check
.\.venv\Scripts\python.exe -B -m scripts.verify_local
.\.venv\Scripts\python.exe -B -m unittest discover -s tests -v
```

`requirements.txt` pins direct dependencies; `requirements.lock.txt` records the full tested Windows environment. For an exact Windows environment use `pip install -r requirements.lock.txt`. Keep the same Python major/minor version when reproducing the lock. The tests use synthetic game responses and real local A2A processes; they never contact the game or Groq.

## Configure private access

First use separate **practice** accounts. The assessed pilots must be two newly registered Nebula accounts named `AI26-Gxx-A` and `AI26-Gxx-B`; replace `xx` with your actual group number. Obtain registration codes through [SpaceMolt Dashboard](https://spacemolt.com/dashboard). Registration is permanent: do not repeat an ambiguous request.

```powershell
# Replace these with your actual practice usernames before running.
.\.venv\Scripts\python.exe examples\pilot_setup.py register --username PRACTICE-A --empire nebula
.\.venv\Scripts\python.exe examples\pilot_setup.py register --username PRACTICE-B --empire nebula
# For an existing pilot, privately enter its password when asked:
.\.venv\Scripts\python.exe examples\pilot_setup.py status --username PRACTICE-A
.\.venv\Scripts\python.exe mas_solution.py save-key
Copy-Item config.example.json config.json
```

The setup helper stores passwords under the `spacemolt-course-test` OS keyring service. `save-key` stores the Groq key under `spacemolt-mas/groq-api-key` using hidden input. `GROQ_API_KEY`, if already set privately, takes precedence. No API keys, passwords or registration codes belong in JSON configuration, reports, screenshots or this chat.

Edit `config.json`: replace both practice names, keep `mode: "practice"`, and use one shared `data_dir` for every service. The four worker URLs must be distinct loopback ports. The configuration contains public settings only. Change the objective and safety limits there before a run; each worker independently enforces them.

## Run the MAS

Open **five** PowerShell terminals in this folder. Run one command per terminal after replacing usernames to match `config.json`:

```powershell
# Terminal 1
.\.venv\Scripts\python.exe mas_solution.py worker --config config.json --pilot PRACTICE-A --role mining
# Terminal 2
.\.venv\Scripts\python.exe mas_solution.py worker --config config.json --pilot PRACTICE-A --role trading
# Terminal 3
.\.venv\Scripts\python.exe mas_solution.py worker --config config.json --pilot PRACTICE-B --role mining
# Terminal 4
.\.venv\Scripts\python.exe mas_solution.py worker --config config.json --pilot PRACTICE-B --role trading
# Terminal 5: begin with one bounded decision
.\.venv\Scripts\python.exe mas_solution.py coordinator --config config.json --cycles 1
```

After inspecting the first result, a longer run uses `--cycles 20`. No approval is requested for each game action. Stop the coordinator/workers with Ctrl+C. Run one coordinator per group directory; an OS file lock prevents overlapping coordinators and baseline runs.

The mining service inspects missions, cargo and charted deposits; the trading service inspects held ore, missions and exchange data. Both return schema-validated proposals. The coordinator's single model call picks a concrete proposal and supplies a rationale. Its response cannot invent parameters or select combat/transfers. Workers retrieve the original proposal from durable memory and obtain fresh ship status before execution.

Only immediate exchange sales are enabled; posting an order is not sufficient evidence of a sale. No purchases, direct gifts, faction transfers or combat are enabled. Local travel uses charted coordinates and a conservative **round-trip** fuel estimate plus reserve. `find_route` alone covers jump fuel, not the local leg. Unknown hull, cargo, location or module-penalty fields block the relevant action. Inter-system jumps are disabled in this local-mining implementation. Two pilots exploring one starting system each can already meet the combined two-system target; verify the platform counters instead of assuming this.

The adapters retain raw sanitized typed observations. Since the live response contract could not be fetched here, use practice to verify compatibility. If a current server response differs, inspect its discovered schema/help and update `enterprise/game.py`; do not fill unknown safety fields with guessed values. Automatic refueling/purchases and advanced mission chains are outside the current policy. Low fuel or damaged hull can require ending the mission and revising the strategy on practice pilots.

## Assessed runs

Create `config.assessed.json` from the example, or use the supplied `config.group.json` for MunaGroup_Fahid and MunaGroup_Abdullah. Set actual pilot names, `mode: "assessed"`, one shared data directory, and `fresh_nebula_pilots_confirmed: true` only after checking the accounts. The menu's setup option records that factual confirmation. Nonstandard names are supported technically but explicitly flagged as a mismatch with the PDF; instructor acceptance is not assumed. Start all four workers with **that same file**, then run the coordinator with it. Workers verify the authenticated username and Nebula empire in live state before returning assessed proposals.

Assessed session start/stop is automatic around the coordinator. The seven consecutive calendar days begin on the first assessed start, using Pakistan time. Limits are shared across both pilots/services: eight aggregate hours, 300 model requests, 250,000 input/output tokens and two requests per rolling minute. SDK retries are disabled; unknown model usage retains a conservative reservation. The coordinator waits before requesting fresh assessments when rate limited. It checks runtime before dispatch and workers check again before acting. A request accepted just before a deadline may return after it; schedule a buffer before the eight-hour end.

```powershell
.\.venv\Scripts\python.exe mas_solution.py status --config config.assessed.json
```

All runs that count toward the group limits must use this one assessed ledger. Keep assessed and practice directories separate, and never reset or split the assessed ledger to evade limits. The original manual `scripts.runtime` and example `scripts.budget` utilities are for the instructor demos; the enterprise uses `runs/.../limits.sqlite3` as its shared ledger. Include any other assessed model calls honestly in the group's total, or avoid them entirely.

## Recovery and replay

A completed task returns its saved result after restart. Reusing its ID with different arguments/pilot/role is rejected. A timeout after sending a mutation is **uncertain**: the pilot remains locked, and no action is replayed automatically. A missing worker leaves a persistent pending dispatch; restart the worker and coordinator to deliver the same application task ID.

1. Stop the coordinator and all workers if a mutation is uncertain. Inspect task state with `status`.
2. Read the actual game state using the read-only command below and the public profile/receipts.
3. Reconcile using real evidence. The command requires all configured worker ports to be stopped and refuses to reopen the old task ID.

```powershell
.\.venv\Scripts\python.exe mas_solution.py inspect --config config.assessed.json --pilot AI26-Gxx-A
.\.venv\Scripts\python.exe mas_solution.py reconcile --config config.assessed.json --task-id ACTUAL-ID --outcome applied --evidence "Observed official receipt ID and current inventory; describe the actual check"
# After a hard coordinator crash only: closes its still-open runtime session conservatively.
.\.venv\Scripts\python.exe mas_solution.py stop-session --config config.assessed.json
```

Use `--outcome not_applied` only when live evidence proves that. A fresh task may be planned afterward. Keep the reconciliation evidence and explain the uncertainty during the defense. A hard crash leaves runtime open until explicitly stopped, so unaccounted downtime cannot make usage appear smaller.

To demonstrate completed-task replay, restart its worker and run:

```powershell
.\.venv\Scripts\python.exe mas_solution.py replay --config config.assessed.json --task-id ACTUAL-COMPLETED-ID
```

## Deterministic baseline

Prepare a separate practice configuration and practice pilots in a comparable initial state. Use a separate directory such as `runs/baseline`. Do not use assessed profiles. The baseline uses the same MCP adapter and safety checks, selects the highest-priority role proposal in one process, and uses no LLM or A2A.

```powershell
.\.venv\Scripts\python.exe baseline.py --config config.baseline.json --cycles 10
```

Compare it with a practice MAS run under the same elapsed time, safety bounds and comparable starting ships/cargo/market conditions. Record before/after **counter deltas**, not unrelated cumulative totals. Fill `docs/REPORT.md` with actual observations. The supplied offline score calculator remains `python -m scripts.platform_score`.

## Submission

Read `docs/ARCHITECTURE.md`, `docs/AUDIT.md`, `docs/DEMO.md` and `docs/REPORT.md`. Add both students' details, exact public URLs, measured baseline/MAS outcomes, genuine sale evidence and the AI-assistance disclosure. Keep the live public profiles available for the TA.

```powershell
# Source/development package; includes explicit incomplete-evidence status:
.\.venv\Scripts\python.exe -m scripts.build_submission
# After an actual assessed run, export sanitized logs and usage into the ZIP:
.\.venv\Scripts\python.exe -m scripts.build_submission --config config.assessed.json
```

The output ZIP is in the parent assignment directory. The builder excludes `.venv`, credential files, raw SQLite databases, local config and pre-existing logs. It includes source, pinned dependencies, docs, tests and local verification evidence. A manifest explicitly states that live results and defense items still require verification; a ZIP by itself does not prove the assignment complete.

Official references: [getting started](https://spacemolt.com/docs/getting-started), [API common objects](https://spacemolt.com/api.md), [miner guide](https://spacemolt.com/docs/guides/miner), [trader guide](https://spacemolt.com/docs/guides/trader), [fuel guide](https://spacemolt.com/docs/guides/fuel). These are technical references; the attached PDF supplies the marking rules.
