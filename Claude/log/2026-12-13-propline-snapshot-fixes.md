# PropLine odds snapshots: fixes from Codex review (#2304)

**Change:** observation timestamp taken after the response (request time kept separately) so post-start quotes are never archived as pre-match; quote withdrawals recorded (price null) and deltas compared with the previous successful state only; reset-window ticks skipped instead of ending the run; one file per run (`HH-<run>.json.gz`) so a second dispatch cannot replace samples.
**Tests:** `tests/test_propline_odds_snapshot.py` OK.
**Rollback:** revert this PR.
