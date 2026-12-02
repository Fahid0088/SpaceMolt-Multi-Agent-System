# Easiest way to run your assignment

Configured pilots: **Muna_Fahid** and **Muna_Abdullah**.

**Local update, 2 December 2026:** both pilots were successfully registered and both authenticated MCP connection checks passed. Their generated passwords are already in Windows Credential Manager. Do not register these names again or replace the saved passwords with the website registration code. The application now recognizes the live MCP text status headers.

The group requested these exact pilot names on 2 December 2026. To create them, run the two commands below **only if you do not already own these pilots**. Each command prompts privately for your dashboard registration code and saves the generated password in the Windows credential vault. After both succeed, menu **1** can confirm that these newly registered accounts are Nebula pilots. If registration times out or reports an existing username, check the dashboard before retrying. These names remain a disclosed deviation from the PDF naming format.

```powershell
.\.venv\Scripts\python.exe examples\pilot_setup.py register --username Muna_Fahid --empire nebula
.\.venv\Scripts\python.exe examples\pilot_setup.py register --username Muna_Abdullah --empire nebula
```

Group members: **Fahid Imran (23i-0061)** and **Abdullah Qadri (23i-0089)**.

## Optional GitHub execution when this PC cannot reach the game

Prepared on 2 December 2026; hosted live execution is not yet verified. This runs the same four A2A services and MCP coordinator on a GitHub-hosted Windows machine. It requires a manual workflow start and does not run on pushes.

1. In your repository, open **Settings → Secrets and variables → Actions → New repository secret**. Add `SPACEMOLT_PASSWORD_FAHID`, `SPACEMOLT_PASSWORD_ABDULLAH`, and `GROQ_API_KEY`. Values are the two generated pilot passwords and your private Groq key; enter them only in GitHub's secret fields.
2. Open **Actions → SpaceMolt cloud check and run → Run workflow** on `main`. Leave `action` as **check**. It only tests both pilot logins and uses no LLM request.
3. If that run passes, start the workflow again with **one-decision** and confirm **fresh_nebula_confirmed** only if both pilots were newly registered for this assignment in Nebula. This is real autonomous execution and can change game state. It chooses one bounded action, subject to the shared runtime, model budget, schema and ship-safety checks.
4. Download **spacemolt-submission-attempt-N** from the run's artifacts for actual logs/report/source. **spacemolt-state-attempt-N** retains durable task/budget records for the next cloud run. Keep it; a missing or expired ledger blocks subsequent runs rather than resetting your allowance. Reruns create separate artifacts instead of deleting the earlier state.

Use one assessed ledger across local/cloud execution. The initial local runs here never reached assessed gameplay or model planning; if you later run assessed work locally, migrate its actual ledger before resuming in the cloud. Do not run an independent local coordinator alongside the cloud workflow. If a cloud run is interrupted during a mutation, inspect/reconcile its saved state before continuing. Keep artifacts and include any cloud results honestly in the assignment. Do not delete state to evade the group caps.

## Which credentials you need

- **Groq API key:** create it at https://console.groq.com/keys after signing in. The configured model is `openai/gpt-oss-20b`. This supplies LLM planning, not game login.
- **SpaceMolt registration code:** get it after signing in at https://spacemolt.com/dashboard. It is for creating a new pilot, not for logging an existing pilot in. Do not register these usernames again if they already exist.
- **Pilot passwords:** use the generated passwords from pilot registration. The account owner can reset/recover access through the SpaceMolt dashboard. Your website account password, registration code and optional game-client API key are not substitutes for the pilot passwords in this implementation.

For local private storage, choose menu **1** or **8**. Do not paste secrets into chat, source files, screenshots or the report.

## Local execution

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
