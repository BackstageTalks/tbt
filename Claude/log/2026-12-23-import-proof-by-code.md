# 2026-12-23: an import dry-run stays valid while the import code is unchanged

**Why:** the guarded CDB import accepted a dry-run only from the exact same main commit. A dry-run takes about 25 minutes and main moves several times a day, so a finished batch was refused after commits that only changed the logo or Pulse (runs 51334296552 and 51339897474 passed and were never used).
**Change:** the write now compares the dry-run commit with its own. `scripts/cdb_import_code_unchanged.py` follows every import and script the workflow can run. Any change there, in the workflow, its request file, requirements, other non-Python files under `api/` and `scripts/`, added or removed modules, or repository-wide settings makes the dry-run invalid. If the comparison fails, the write is refused. The API.SH and Matchstat chains repeat the dry-run only in that case.
**Unchanged:** batch digest, exact year pins, writer lock, backup, readback, NULL-only rule. A batch still becomes stale when its CDB year changes.
**Risk:** a dependency loaded in a way the script cannot see would not count; dynamic script names are followed too. **Rollback:** revert, the exact-commit rule returns.
**Tests:** `test_import_main_moved.py`, `test_cdb_matchstat_batch.py`; full suite in the PR.
