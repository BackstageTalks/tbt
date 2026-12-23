# 2026-12-20: VALUE daily cap across refreshes (follow-up to #2511)

**Change:** the 3-a-day VALUE cap now also counts picks already issued earlier in the betting day, so intraday refreshes cannot exceed it; issued picks stay visible. The frozen research selector `legacy_market_selection_v18.py` passes its own 15 % threshold again. Both were Codex review findings on #2511.
**Tests:** `tests/test_value_daily_cap_20261220.py` plus snapshot and selector suites. **Risk:** none beyond fewer late VALUE rows. **Rollback:** revert.
