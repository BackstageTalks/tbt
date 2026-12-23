# 2026-12-22: PropLine nightly closeout retired

**Why (owner approved after one night of proof):** no job reads it. On 22 December at 22:16 UTC the evening board in the snapshots held every quote the closeout had in its extra markets: 1,218 handicaps in 52 matches and 276 player games in 29. Neither saw tiebreaks or break points that night; both ask for them.
**Change:** workflow, collector and its tests removed; the storage helpers other collectors use moved to `propline_archive.py`. The evening ace job has its own concurrency group. The daily yield report no longer lists the job.
**Saving:** 58 to 101 PropLine requests a night and one job.
**Unchanged:** snapshots, evening aces, API.SH reference, archives, model, picks, CDB.
**Owner:** switch off the cron "PropLine Nightly Closeout"; it would only get HTTP 404. **Rollback:** revert the PR.
