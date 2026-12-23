# 2026-12-23: Matchstat stores its ZIP in the same release call

**Why:** the collect job published the raw release and uploaded the ZIP afterwards. Releases are immutable, so the upload got HTTP 422. The build then had to read every raw file one by one and stopped at its GitHub quota guard (run 51283696988, daily run 51283444932).
**Change:** the ZIP is built first and passed to the single `gh release create` with the raw files. If packing fails, the raw files are still stored and the job fails visibly.
**Unchanged:** provider calls, raw files, CDB import and its guards. The release of 23 December stays without a ZIP.
**Tests:** `tests/test_matchstat_private_pool.py` runs the real step against a mocked `gh`: with a pool, with a failed pack and without a pool. **Risk:** a real packing failure now stops the daily build. **Rollback:** revert.
