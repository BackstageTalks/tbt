# 2026-12-21: CDB fill logs progress live

**Why:** the 11:05 UTC fill (run 50786603592) held the CDB writer lock for 100 minutes and printed nothing after 11:05:47, not even the "lock acquired" line, so the cause of the stall cannot be read. Python buffered its output and the cancel discarded it. Normal daytime fills take 4 to 20 minutes.
**Change:** `PYTHONUNBUFFERED=1` for both fill jobs, so the next stall shows where it waits. No change to collection, quotas, lock or CDB.
**Tests:** `tests/test_cdb_fill_unbuffered_20261221.py`. **Rollback:** revert.
