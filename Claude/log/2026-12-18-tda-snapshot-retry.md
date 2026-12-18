# 2026-12-18: TDA audit waits out a CDB publication

**Observed:** check run 50313273130 stopped on a checksum mismatch of history-2026.parquet while the CDB was being published. No provider call, day not claimed.
**Change:** up to five snapshot attempts over 7.5 minutes; a mismatch that persists still stops the job before any provider call.
**Tests:** tests/test_tda_audit.py. **Risk:** none for the CDB (read-only). **Rollback:** revert PR.
