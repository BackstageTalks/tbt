# 2026-12-30: old API.SH research jobs no longer use the harvest key

**Why:** #2792 also gave `ASHATP` to four manual research workflows. They do not write to the shared ledger, and one defaults to 300 calls, so the limit of 30 a day was not guaranteed (finding of the independent review of #2792).
**Change:** `ta-year-end-elo-backtest`, `apish-cdb-pilot`, `apish-reference-snapshot` and `apish-tennis-abstract-smoke` read only their former secret `ASH`. Without it they stop before any provider call. The daily run and the two manual collection workflows read exactly `ASHATP` and `ASHWTA`, with one ledger and one concurrency group. Their fallback to `ASH` and `ASH_B` is removed; both new secrets exist since 30 December.
**Tests:** a new test allows the harvest keys only in the workflows that share the ledger and forbids the fallback. A missing key stops the run before any call (test_two_keys_cli_needs_exactly_two_secrets).
**Risk:** the research jobs stay unusable until `ASH` exists again; their work is done by the daily run. Limits, model and web are unchanged. **Rollback:** revert this PR.
