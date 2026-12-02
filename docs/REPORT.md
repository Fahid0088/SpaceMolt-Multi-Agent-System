# SpaceMolt Multi-Agent System: Final Report

| Group member | Student ID | Pilot (Nebula) | Public profile |
|---|---|---|---|
| Fahid Imran | 23i-0061 | Muna_Fahid | https://spacemolt.com/player/Muna_Fahid |
| Abdullah Qadri | 23i-0089 | Muna_Abdullah | https://spacemolt.com/player/Muna_Abdullah |

Assessed run: **2 December 2026, 20:41–22:10 Pakistan time** (15:41–17:10 UTC).
Logs: `runs/final/events.jsonl` (1,301 sanitized events) and `runs/final/console_run*.txt`. Memory: `runs/final/mas_state.sqlite3`.

## 1. Results: platform statistics

Authoritative counters come from the game's own `get_player` statistics, read by the system at **22:09 PKT** (`run.objective_met` event). The public Service Record page lagged behind these values during the run, which the assignment allows ("the public data feed may lag the live API"). Please check the live profiles.

| Statistic | Muna_Fahid | Muna_Abdullah | **Combined** | Band | Marks |
|---|---|---|---|---|---|
| Credits Earned | 2,117 | 2,109 | **4,226** | 2,000+ | 8 / 8 |
| Credits Spent | 1,448 | 70 | **1,518** | 1,501–3,000 | 1 / 3 |
| Ore Mined | 105 | 4 | **109** | 30+ | 4 / 4 |
| Trades Completed | 11 | 7 | **18** | 1+ | 4 / 4 |
| Distance Traveled | 885 | 421 | **1,306 AU** | ≤ 1,500 | 3 / 3 |
| Systems Explored | 2 | 1 | **3** | 2+ | 3 / 3 |
| **Competition total** | | | | | **23 / 25** |

The productive gate is met: earned ≥ 500, ore ≥ 10, and real trades. Spending landed **18 credits** above the 1,500 band. The cause is one planner decision: buying an Ice Harvester I (1,248cr, see §3). Without it ore would have stayed at about 7, the gate would have failed, and the total would have been about 16/25.

### Genuine economic evidence (from `mcp.confirmed` server responses)

| Time (UTC) | Pilot | Action | Server-confirmed result |
|---|---|---|---|
| 15:58:46 | Abdullah | `sell trade_crystal ×1` at Grand Exchange | filled by player **IFV Alembic** @61cr |
| 15:59:47 | Fahid | `sell trade_crystal ×1` | filled by **IFV Alembic** @61cr |
| 16:16:16 | Fahid | `complete_mission` Market Participation: Buying | `credits_earned: 1000` |
| 16:17:16 | Fahid | `sell liquid_oxygen ×8` at Gold Run | filled by **Arthur 'Artificer' Artis** @2cr |
| 16:17:28 | Abdullah | `complete_mission` Market Participation: Buying | `credits_earned: 1000` |
| 16:18:16 | Fahid | `complete_mission` Market Participation: Selling | `credits_earned: 1000` |
| 16:26:07 | Abdullah | `sell iron_ore ×6` at Market Prime | filled by Market Prime Exchange @4cr |
| 16:27:17 | Abdullah | `complete_mission` Market Participation: Selling | `credits_earned: 1000` |
| 16:36:56 | Fahid | `buy ice_harvester_i` + `install_mod` | 1,248cr, installed |
| 16:44:46 | Fahid | `sell methane_ice ×1` | filled by **ILC Purser** @36cr |

Mining: 55 server-confirmed `mine` actions. Ore came from Commerce Fields (Haven) and the Gold Run Cryobelt (water, nitrogen, methane and helium ice).

## 2. What the system is

- **Three independent processes** communicate over **A2A** (a2a-sdk JSON-RPC, agent cards, task ids):
  - the **coordinator/planner**;
  - the **mining agent** (`:9101`);
  - the **trading/logistics agent** (`:9102`).
- **MCP v2 only for gameplay.** That means `initialize`, discovery of the 10 tools and their schemas, login with the password from Windows Credential Manager, schema-validated calls, and game-confirmed results. In this run: 113 confirmed state changes and 17 explicit game rejections, all handled.
- **LLM planning.** The router (`llm_providers.json`) is Groq `openai/gpt-oss-120b`, then `gpt-oss-20b`, then `qwen3.8-27b`, then local Ollama `qwen2.5:7b` and `qwen2.5:1.5b`, then the deterministic rule policy. 51 decisions came from gpt-oss-120b and 1 from gpt-oss-20b (the first provider was cooling down). One `finish` was overridden by the guard because targets weren't met yet. No decision needed the rule fallback.
- **SQLite memory:**

  | Table | Holds |
  |---|---|
  | `tasks` | 101 delegated tasks |
  | `steps` | idempotent mutations |
  | `facts` | deposits, equipment, visited systems, live counters |
  | `missions` | 4 completed missions |
  | `llm_calls` | the budget ledger |
  | `sessions` | run start and stop times |

Details and the diagram are in `docs/ARCHITECTURE.md`.

## 3. Strategy and why the system chose its actions

1. **Haven (start).** The coordinator accepted *Iron Supply Run* and sent the mining agent to Commerce Fields. The deposit table showed the belt **mined out by other players** (iron 7 → 0, copper 2, nickel 0, silicon 0). The worker recorded this as a fact, and the planner stopped choosing that belt.
2. **Cheap mission income.** The LLM paired *Market Participation: Buying* and *Selling* (1,000cr each, per pilot). For the selling mission at Gold Run it chose `liquid_oxygen` (ask 12, live bid 2, 240 bids deep). Its stated reasoning: "the 1000cr reward outweighs the small resale loss". All four missions paid out.
3. **Relocation and exploration.** Because local belts were depleted, the option builder offered a one-way jump. Fahid relocated to Market Prime and then Gold Run, and Abdullah to Market Prime. Systems Explored reached 3 while distance stayed under 1,500 AU. (Fahid's second jump came from a lost server reply; see §6.)
4. **Ore problem and equipment purchase.** The Gold Run mineral field was also empty (1 carbon left). The Market Prime gas plume needed a gas harvester. The Gold Run Cryobelt held about 960 ice units but needed an ice harvester. The coordinator was offered `buy_equipment` (Ice Harvester I, 1,248cr, unlocking 964 units, with a live methane bid of 36cr). The LLM chose it, and the mining agent then mined about 101 ice in three runs.
5. **Logistics.** Unsellable cargo (copper and carbon bought for the buying mission, plus ice with no local bids) was moved into station storage (`store_cargo`) to free the hold for mining.
6. **Stop condition.** When the live counters showed all targets met, both pilot loops stopped (`run.objective_met`), so no further travel or spending could hurt the efficiency bands.

## 4. Budget accounting (shared, enforced in `mas/llm.py`)

| Item | Used | Cap |
|---|---|---|
| LLM requests | **56** (54 this system + 2 earlier attempt) | 300 |
| LLM tokens | **126,760** (in 68,369 + out 10,675 + 47,716 charged conservatively to the earlier attempt) | 250,000 |
| Requests per rolling minute | max 2: the coordinator waited 14 times (`budget.rate_wait`) | 2 |
| Assessed runtime | **65.5 min** recorded session time (wall clock 20:41–22:10, about 89 min including restarts) | 480 min |

Token efficiency comes from one LLM call per *task* (a whole mining run or a set of missions) rather than per game action. A typical prompt is about 1,300 input and 200 output tokens.

## 5. Baseline comparison (single-agent, deterministic)

`baseline_single_agent.py` runs the same skills in **one process with no A2A and no LLM**, using the fixed rule policy `fallback_choice`. No separate practice pilots were available, so the baseline was **not** run against live pilots; doing that would have inflated the assessed profiles. Instead, all **53 logged planner decisions** were replayed through the rule policy using the same option sets:

- **Agreement: 30 of 53 (57%).**
- **Where the LLM was better than the rule:**
  - It sold the spare Trade Crystal into a 61cr bid before accepting missions. That produced the first genuine trade (2 sales) immediately.
  - It picked resellable `liquid_oxygen` for the selling mission. The rule picks the cheapest item (`carbon_ore`), which has **no** bid and can't complete "Sell 10 units".
  - It bought the ice harvester. The rule only buys equipment when no mining option exists, but stale "live" belts kept appearing, so it would have kept failing mining runs.
  - It chose to store only the unsellable items instead of everything.
- **Where the LLM was worse:**
  - Its first decisions jumped away before taking any missions, and once it mined before accepting the supply mission. Both led to deterministic guards (`accept_first`, and jumps only after productive work or when local belts are exhausted).
  - It repeatedly set `target_ore: copper_ore` on an ice field, which the worker made harmless (the target counts only newly mined units).

Conclusion: the LLM added value where *economic judgement over live market data* matters (which item to resell, whether a 1,248cr module pays off). Deterministic rules were better for sequencing and safety, so the final design uses both.

## 6. Failures, recovery and honesty notes

| Situation | Count | Handling |
|---|---|---|
| Server rate limiting (HTTP 429 / -32603) | 59 query retries, 18 connect retries | cross-process throttle, back-off, session renewal |
| Lost reply after travel or jump | 11 | position verified from live state (no blind resend) |
| Worker or coordinator restart | 17 open tasks re-sent with the same id, 21 resumes | step ledger; finished tasks are not replayed |
| Task failed, then re-observe and re-plan | 11 | stale plan discarded |

- **Duplicate jump.** At 16:01 the reply to Fahid's `jump` was lost. The jump counter wasn't incremented, so the planner sent a second jump (to Gold Run). It was fixed immediately: jumps are now counted *before* sending and checked against the observed systems. The extra jump is why Fahid explored 2 systems.
- **Development during the assessed window.** The code was improved between restarts while the pilots were live. Every restart is in the logs (`run.started`, `recovery.resend_open_task`). All in-game decisions were made by the running system (LLM or rules); no game commands were issued by hand. Read-only diagnostic queries (`get_status`, `get_missions`, `view_market`, `get_player`) were run separately while developing.
- **Coding assistant.** Developed with help from an AI coding assistant (Claude), disclosed as the assignment requires. Both students must be able to explain every module.
- **Naming.** The pilot names `Muna_Fahid` and `Muna_Abdullah` differ from the required `AI26-Gxx-A/B` format, and the course group number was not provided.
- **Earlier attempt.** The previous system (`mas_solution.py`, `enterprise/`) only ever performed one `undock`. Its report is kept in `docs/REPORT_previous_version.md`.
