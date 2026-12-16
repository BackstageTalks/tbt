# 2026-12-16 — TA year-end Elo backtest: persisted table lacks one champion input

**Cause:** run 49728568324 archived all profiles (286 ok, 9 not found, 1 unresolvable) but the fit stopped: `atp_surface_opponent_form_diff` is newer than the persisted training table.
**Change:** that single named input is left out of both arms and listed in the report; any other missing input still fails.
**Limit:** the baseline is slightly weaker than the champion, so a KEEP result must be confirmed on a rebuilt table; a DROP result stands.
**Risk:** read-only, no API credits (all players archived). **Rollback:** revert PR.
