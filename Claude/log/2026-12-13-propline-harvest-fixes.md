# PropLine harvest: retry and recovery fixes (Codex review on #2289)

**Change:** failed requests (404/429/5xx/transport) no longer mark a player done; full 2026 pages keep a pagination cursor even without new cells; fetch registry is committed only after a successful `propline_nightly_cdb.py publish` (failed import → re-fetch next run).
**Tests:** `tests/test_propline_stats_harvest.py` OK.
**Risk:** a failed publish costs repeat requests for the same players (bounded by daily key quota).
**Rollback:** revert this PR.
