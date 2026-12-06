# C-052: repin one-shot orphan CDB lock recovery

- Run 47691501983 attempt 1 failed at 20:58 UTC on a GitHub API rate limit while releasing the global writer lock; all 8 jobs are terminal and tag blinq-cdb-global-writer (ba882fc5…) still names that owner, blocking all collection.
- Repin scripts/recover_exact_orphan_cdb_lock_once.py to that exact run/attempt/SHA (all existing checks unchanged: terminal failed run, all jobs completed, exact annotated owner, re-read before DELETE) and add a manual-only workflow to execute it once.
- Rollback: revert; the script refuses any other lock.
