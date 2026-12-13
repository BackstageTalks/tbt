# #2169 coverage-first: exact missing masks + PropLine no-gain cooldown

**Change:** Matchstat `run_players` ranks players by exact per-side missing mask (service/return pair weight 3, plus serve won, 1st/2nd serve, aces, DF, BP); previously a match with both `service_points_total` was skipped even with return/BP/aces missing. PropLine harvest parks the no-gain streak (`cooldown_until`, 7 d) on `no_gain_40`; `plan` skips it until the player has a newer match.
**Unchanged:** quotas, keys, caps, schedules, CDB writer, model, offer, web.
**Tests:** `tests/test_matchstat_bulk_collect.py`, `tests/test_propline_stats_harvest.py` (23 passed locally).
**Risk:** priority order only; no extra calls. **Rollback:** revert this PR.
