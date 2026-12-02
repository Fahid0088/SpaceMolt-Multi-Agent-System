# Evidence status ? corrected 2 December 2026

This is a partial submission. No earned-credit, mining, filled-sale, mission-reward or measured baseline result is demonstrated.

## Offline tests

`local_verification.txt`, `targeted_verification.json`, `cloud_verification.txt`/`.json` and `live_adapter_verification.txt` document offline tests. **Game responses in these tests are synthetic.** Despite its filename, `live_adapter_verification.txt` contains fixture logins, TEST sales and confirmations; it is not a live game run. Real loopback A2A tests local processes only. Historical records have different scopes/counts and must not be added together.

## Saved run artifacts

`run_events.jsonl`, `connection_check.json`, `connection_error.json`, `usage.json` and `RUN_SUMMARY.md` are exported from the configured run directory when building with `--config config.group.json`. They are separate from test transcripts. `RESULTS_AUDIT.json` identifies the audited event snapshot and the one saved undock receipt. These artifacts were not independently authenticated against current public profiles in this audit.

The saved connection checks show 250-credit balances and Nebula status for both pilots. They do not prove registration history, fresh-account eligibility or earned credits. The audited run records one undock for Muna_Fahid and one model usage record, with no mining or sale receipts. Economic counters remain unknown. The budget ledger has an open session; exported elapsed runtime is a snapshot, not final duration or proof of productive activity.

`docs/REPORT.md` states the corrected conclusions. Source logs and SQLite ledgers are preserved. No gameplay or model request was made for this correction. Current public counters, economic receipts and a controlled practice baseline are still required before claiming results.
