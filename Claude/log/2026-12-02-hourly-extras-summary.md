# Hourly extras summary: correct read-back for direct extras runs

**Change:** `build_run` gets `primary_mode`; `hourly_collection_summary.py` passes `extras` when `MODE=extras`. The workflow labels direct hourly extras as `primary`, so the summary used to read `statistics_readback.json` and reported 0 verified attempts despite a VERIFIED extras CDB read-back (run 46876966331: 450 attempts, 447 markers, 224 matches). The direct extras phase now reads `extras_readback.json`, is bucketed as extras, and the fallback phase is skipped in that mode so one read-back is never counted twice.

**Tests:** `tests/test_hourly_collection.py` – 450/450 verified, 447 markers, 993.3 markers/1000 attempts; zero-gain VERIFIED stays verified; FAILED/missing read-back stays unverified; mixed run counts 450, not 453. `pytest tests/test_hourly_collection.py tests/test_hourly_extras_fallback.py` → 64 passed.

**Risk:** reporting only; no quota, CDB writer, model or limits change. Statistics mode unchanged (default `primary_mode="statistics"`).

**Rollback:** revert this PR.
