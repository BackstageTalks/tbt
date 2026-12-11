# Matchstat daily orchestrator (#2160)

- New `matchstat-daily.yml` (manual / external cron, one call): dispatches collect → build → guarded import dry-run → guarded import write, waits for each and stops at the first failure. Skips import when the batch has no rows.
- No new writer: CDB changes still happen only inside `cdb-staged-stats-import.yml` (dry-run proof, global lock, immutable backup, persisted read-back, zero-delta re-run). Uses GITHUB_TOKEN with `actions: write` only to dispatch/read runs in this repo.
- First manual pass 2026-12-11: run 48865486474 wrote 1 340 matches / 11 191 values, verified read-back, 0 overwritten.
- Rollback: delete the workflow.
