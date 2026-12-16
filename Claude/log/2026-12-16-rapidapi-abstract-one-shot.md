# 2026-12-16 — RapidAPI Tennis Abstract one-request transport check

- BEFORE: direct ASH pilot run 49670150402 returned 1,500 rows/3 calls and 379 candidate NULL fills; RapidAPI transport not yet measured. Raptor measured separately in run 49727180208. No repeat of either prior run.
- AFTER target: one GET to documented RapidAPI /tennisabstract/v1/matches with limit=500, raw=0; use existing RAPIDAPI_KEY and unmodified shared reservation, no retries or pooling. Choose highest-priority main-tour gap via existing API.SH pilot; strict pairing and aggregate marginal NULL-fill metrics against hash-verified read-only CDB. No raw payloads or private rows in logs. No write, deploy, model or scheduler changes.
- Tests: existing tests/test_apish_cdb_pilot.py plus adapter offline 500-row and oversized response checks before network; log-contract check. One push on isolated branch, run attempt 1 only.
- Risk: one authorized BASIC request. If no valid response/body, stop and report. This measures a single player, not representative long-term yield. Rollback: leave PR unmerged; no production change.

## Verified result — 2026-12-16

- Run [49732500200](https://github.com/BackstageTalks/tbt/actions/runs/49732500200), job 153202509394, tested revision 3f9030757819b5bbf702164e1f8b6746fcd12e5c, SUCCESS; 5 pytest passed, offline adapter passed, log-contract passed. CDB manifest SHA-256 0a6ea13958237ee55780c80601545388e7e930d22852a547f9e15e53c5bec517 independently verified. One provider call, one credit, 0 CDB writes.
- 500 rows returned, next page available; 414 strictly paired, 27 matches with 100 candidate NULL fills: 38 first-serve win, 38 second-serve win, 20 break-point return win, 4 break-point serve win. No new ACE/DF on this one sample. 18 all-null records, 23 value conflicts, 31 unmatched, 12 retired/no score, 2 ambiguous. 8 main-tour and 19 unclassified matched gap records.
- Response credit headers: limit 50, remaining 46, reset 2,654,658 seconds. Request headers show 500,000 limit / 499,998 remaining, NOT the usable credit quota. A future autonomous collector must enforce the host-specific credit header separately from the existing global shared budget, stop before exhaustion, and not automatically follow next_offset unless worth another credit. This one-shot test does not implement production credit accounting.
- No production changes, no seven-account pooling or validation, no additional provider calls authorized by this log-only update. No merge/deploy. The workflow path trigger excludes this log-only update.
