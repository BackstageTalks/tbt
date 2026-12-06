# C-052: repin one-shot orphan CDB lock recovery

- Run 47691501983 attempt 1 failed at 20:58 UTC on a GitHub API rate limit while releasing the global writer lock; all 8 jobs are terminal and tag blinq-cdb-global-writer (ba882fc5…) still names that owner, blocking all collection.
- Repin scripts/recover_exact_orphan_cdb_lock_once.py to that exact run/attempt/SHA (all existing checks unchanged: terminal failed run, all jobs completed, exact annotated owner, re-read before DELETE) and add a manual-only workflow to execute it once.
- Rollback: revert; the script refuses any other lock.
- Tests: `PYTHONPATH=api:scripts python -m pytest -q tests/test_recover_exact_orphan_cdb_lock_once.py` → 7 passed (mocked GitHub API: wrong SHA, non-terminal run/jobs, owner mismatch, lock moved during recovery, happy path). No real recovery was executed in CI.
- Risk: the workflow DELETEs the live lock ref once; it can only match the pinned abandoned SHA of terminal run 47691501983/1, so a live writer is never removed. If any check fails it exits non-zero without deleting; then inspect manually. Must be re-pinned (or removed) before any future reuse.
