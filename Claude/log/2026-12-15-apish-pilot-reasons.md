# 2026-12-15 — API.SH pilot: reason for rejected stats

**Change:** `apish_cdb_pilot.py` reports why a row is rejected (null / zero / inconsistent) per source level; ITF queues go first so a 3-call run covers ITF-M, ITF-W and ATP.
**Evidence:** owner-run 30-call pilot 2026-12-15 22:43 UTC: 8,198 rows, 5,169 invalid_stats with unknown reason, 351 matches / 1,639 values would be filled (1,145 of them break-point rates).
**Tests:** tests/test_apish_cdb_pilot.py. **Risk:** 3 free credits, read-only. **Rollback:** revert.
