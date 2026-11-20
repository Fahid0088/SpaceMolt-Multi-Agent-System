# Easiest way to run your assignment

Configured pilots: **MunaGroup_Fahid** and **MunaGroup_Abdullah**.

Group members: **Fahid Imran (23i-0061)** and **Abdullah Qadri (23i-0089)**.

**Submitting the work completed so far:** use `SpaceMolt_Assignment_Submission.zip` in the parent folder. It is explicitly labeled as a partial submission and includes the report, source, dependency pins, offline evidence and recorded connection failure. No successful live gameplay or measured baseline outcome is claimed. Further setup is needed only if you later continue live execution.

1. Open `SpaceMolt_MAS_Starter` and double-click **RUN_ASSIGNMENT.cmd**. Python 3.11+ must be installed. It prepares the environment and opens one menu.
2. Choose **1** once. Enter both **pilot passwords** and your Groq API key privately. Inputs are hidden. Confirm fresh Nebula accounts only if that is true. No passwords/keys are put in the ZIP.
3. Choose **2**. Wait for **both accounts to pass** authenticated MCP checks. If either fails, fix the connection/password before running. Option **8** replaces saved credentials. This check does not play the game.
4. Choose **9** first for a quick one-decision live trial. If it succeeds, choose **3** for up to 20 decisions. Both options start/stop all four worker processes automatically. Keep the window open. The shared limit permits only two LLM requests per rolling minute, so longer runs include waits. Press **Ctrl+C once** to request a safe stop. Observations alone are not productive gameplay.
5. Open both public profiles and verify the actual earned/spent credits, ore, trades/exchange sales, distance and systems. Record genuine sale evidence. Run again if useful, within the shared limits; there is no reset of your assessed budget or task history.
6. For the required baseline comparison, use **5** with **separate practice pilots**. It runs the deterministic policy without an LLM. Compare with a practice MAS under comparable starting conditions, time and constraints as explained in `README.md`. Do not use assessed pilot activity as practice evidence.
7. Finish **docs/REPORT.md** and **docs/PROFILES.json**: both students' names/IDs, assigned group number, real counters and baseline measurements, and a genuine sale receipt. Read `docs/DEMO.md` for the required individual live defense. Use **4** to create the final ZIP after those edits. It includes source, pinned dependencies, documentation, tests and any actual run logs/usage, plus a generated run summary.

The ZIP is **SpaceMolt_Assignment_Submission.zip** in the parent `Assignment_3` folder. Build it again after later runs or report edits.

**Naming requirement:** your supplied usernames differ from the PDF's `AI26-Gxx-A` / `AI26-Gxx-B` rule. The software runs with your names, but instructor acceptance has not been verified. Fresh-account and Nebula eligibility are still required; the program does not register replacement accounts automatically.

**Current verification:** offline tests pass. Live gameplay is not verified yet because passwords/Groq key are not configured here and prior game-server connection attempts failed. A run must actually succeed before you can claim results. If the menu reports a failed/uncertain action, inspect its logs and use `README.md` recovery instructions. Do not delete the ledger or blindly retry a sale.

If double-clicking does not work, open PowerShell in this folder:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe run_assignment.py
```

Optional commands (the menu runs the same code):

```powershell
.\.venv\Scripts\python.exe run_assignment.py check
.\.venv\Scripts\python.exe run_assignment.py run --cycles 1
.\.venv\Scripts\python.exe run_assignment.py status
.\.venv\Scripts\python.exe run_assignment.py package
```

Store your pilot passwords from registration/dashboard recovery securely. Your website password, registration code and Groq key are different credentials. Enter only the requested pilot password into each pilot prompt.
