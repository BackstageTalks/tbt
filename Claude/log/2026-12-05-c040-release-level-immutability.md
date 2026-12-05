# C-040: release-level immutability is authoritative

- Write run 47522576487 stopped in `prewrite` with "Cannot verify immutable release settings": `GET repos/BackstageTalks/tbt-data/immutable-releases` needs Administration:read, which the runner token lacks. Nothing was written to CDB.
- Owner enabled release immutability on tbt-data on 2026-12-05 (verified via API: enabled=true).
- Fix: a denied settings read is no longer fatal. A readable `enabled: false` still fails closed. The authoritative check before any CDB write stays `immutable is True` on the actual prewrite backup release (`pinned_immutable_inventory`).
- The push trigger now also covers `scripts/cdb_dedup_restore_write.py`, so merging this re-runs the approved write (request unchanged: dry-run 47512392806, 674/7894, years 2022-2026). A repeat after success stages 0 and fails closed ("no positive delta").
- Tests: test_cdb_dedup_restore_write + test_cdb_dedup_restore 63 passed (denied read → write proceeds on the immutable release; disabled → fail before lock). Full suite 7286 passed; 3 local-only r61 import failures.
- Rollback: revert; the prewrite immutable backup and manifest CAS remain the restore path.
