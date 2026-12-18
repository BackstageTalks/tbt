# 2026-12-18: fixes after the first live Raptor + API.SH run (50302158474)

**Observed:** API.SH main 30 calls, 1,850 candidate values, 248 conflicts. Raptor main 28 calls, 18 candidates. Raptor ITF (D, K): 5,872 listed matches, none with statistics. API.SH B, BT, D answered HTTP 402 on the first call. Several Raptor 503.
**Change:** 503 (list, match detail, API.SH) is asked at most once per run and again on another day, pauses the account after three in a row and no longer turns the run red; months closed by a 503 are reopened. A level with 1,000 listed matches and no statistics is probed with one page a week. Raptor rankings are asked per circuit. API.SH player list and WTA surface report (HTTP 400) are not requested.
**Tests:** tests/test_tennis_jobs.py. **Risk:** none for the CDB. **Rollback:** revert PR.
