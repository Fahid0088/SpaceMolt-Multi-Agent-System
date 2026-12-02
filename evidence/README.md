# Evidence status

`local_verification.txt` is an actual captured run of dependency consistency, source parsing, instructor self-tests and the regression suite. The suite includes two independent OS worker processes communicating over real loopback A2A and restart/replay recovery. Game responses in these tests are explicitly synthetic.

The implementation session attempted unauthenticated MCP tool discovery at `https://game.spacemolt.com/mcp/v2`, then retried outside the network sandbox. The first attempt failed to connect and the retry timed out during TLS. An official OpenAPI download also timed out. These failures do not establish that the service is universally unavailable. Published official documentation was accessible through web lookup.

No pilot account was created and no successful authenticated gameplay, real model-provider planning request, competition statistic or live baseline measurement was verified during this preparation. Saved credentials were consulted for read-only troubleshooting without being displayed; credential contents are excluded from this package. There are no fabricated gameplay event logs in this evidence directory.

`targeted_verification.json` summarizes the actual later targeted run of 35 passing offline tests recorded in the assistant execution log. It is distinct from the earlier full-suite transcript. The submission report identifies this as a partial academic submission by Fahid Imran (23i-0061) and Abdullah Qadri (23i-0089).

After actual runs, `python -m scripts.build_submission --config config.assessed.json` exports the selected run's sanitized JSONL, usage summary and public profile URLs into the ZIP. Verify those against the live public pages and include genuine exchange/mission receipts in the report. Keep practice/test activity clearly separate from assessed evidence.

`cloud_verification.json` and `cloud_verification.txt` record the 2 December follow-up tests for the optional manually started GitHub runner and hard-bounded local connection check. Its 45 passing tests are offline; the hosted workflow and live gameplay still need real execution. No private local credentials were transferred to GitHub during preparation.
