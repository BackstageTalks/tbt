# 2 January 2027: review fixes for the hourly tennis price read (#2862)

**Why:** the automatic review of #2862 was posted before the merge and read only after it. All five findings are valid.
**Change:** (1) the GitHub schedule is removed, the external cron stays the sole production scheduler (AGENTS.md) and calls `book=hourly` at 08:05-22:05 Bratislava time, which also settles summer time; (2) on the old key an hourly read is one page, never a full scan; (3) when a bookmaker's whole offer was read, a missing match is withdrawn at once; (4) the optional price-lag shadow gets its response times and hook in the separate-key mode too.
**Tests:** `tests/test_pulse_free_keys.py`, `tests/test_pulse_key_failover.py`. **Risk:** until the external cron calls `book=hourly`, only the existing calls run. **Rollback:** revert.
