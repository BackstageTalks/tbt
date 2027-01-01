# Matchstat: both seasons every day

- Change: the daily run asks for the current season first and spends the calls that are left on the previous season in the same run. This replaces the January rule with odd and even days, which left 416 of 450 free calls unused on 1 January 2027.
- A finished season asks the players never asked first. An answer from after the end of the season is final; earlier answers get one more look after 14 days.
- A request without an answer never closes a player. On a verified first day without a match of the new season the run collects the previous one.
- Unchanged: at most 50 calls a key and day, the keys, pairing and the guarded NULL-only CDB import. No model or offer change.
- Tests: full backend suite; new tests for the season order, the shared cap of a key, a missing previous history and the closing of a season.
- Risk: low. Rollback: revert this change.
