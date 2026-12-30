# 2026-12-30: API.SH harvest on two keys, ATP and WTA

**Why:** #2791 left only the men's histories. The owner wants everything collected on two keys, `ASHATP` and `ASHWTA`, registered by team members. The owner reports that API.SH treats a valid key as verified.
**Change:** the daily run gives each key fixed tasks. ATP: surface speed and Elo once a week, then ATP histories. WTA: 5 player profiles a day, then WTA histories. Each key keeps its own limit of 30 calls a day and 960 a month over all its tasks. A refused key ends its own tasks after one call; the other key never takes them over. Cursors and archives of both histories continue.
**Secrets:** `ASHATP` and `ASHWTA`; until they exist, the former `ASH` and `ASH_B` are read. The manual workflows follow the same names.
**Tests:** tests/test_tennis_jobs.py: fixed tasks, separate limits, refusal, killed run, exact secrets.
**Not verified:** that API.SH accepts either key. `ASH_B` answered HTTP 401 on 26 and 27 December.
**Risk:** if the WTA key is missing, the run stops before any call. Limits, CDB import rules, model and web are unchanged. **Rollback:** revert this PR.
