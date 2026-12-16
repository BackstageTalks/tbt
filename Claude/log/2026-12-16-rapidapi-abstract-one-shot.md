# 2026-12-16 — RapidAPI Tennis Abstract one-request transport check

- BEFORE: direct ASH pilot run 49670150402 returned 1,500 rows/3 calls and 379 candidate NULL fills; RapidAPI transport not yet measured. Raptor measured separately in run 49727180208. No repeat of either prior run.
- AFTER target: one GET to documented RapidAPI /tennisabstract/v1/matches with limit=500, raw=0; use existing RAPIDAPI_KEY and unmodified shared reservation, no retries or pooling. Choose highest-priority main-tour gap via existing API.SH pilot; strict pairing and aggregate marginal NULL-fill metrics against hash-verified read-only CDB. No raw payloads or private rows in logs. No write, deploy, model or scheduler changes.
- Tests: existing tests/test_apish_cdb_pilot.py plus adapter offline 500-row and oversized response checks before network; log-contract check. One push on isolated branch, run attempt 1 only.
- Risk: one authorized BASIC request. If no valid response/body, stop and report. This measures a single player, not representative long-term yield. Rollback: leave PR unmerged; no production change.
