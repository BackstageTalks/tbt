# 2026-12-16 — API.SH archive: tolerate GitHub read lag

**Cause:** run 49726719337 stopped in the profile step: the PUT succeeded but the immediate read-back returned 404.
**Change:** `store()` retries the read-back for up to 60 s and compares the exact blob digest (was: size, once). Also protects the weekly Elo snapshot.
**Tests:** tests/test_apish_reference_snapshot.py. **Risk:** none for CDB/model; archived players are not requested again. **Rollback:** revert PR.
