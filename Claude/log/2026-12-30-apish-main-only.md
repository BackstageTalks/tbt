# 2026-12-30: the API.SH harvest uses only the main account

**Why:** owner decision. On 26 and 27 December API.SH answered HTTP 401 for accounts B, BT and D, so the run was red although the main account collected 30 of 30 calls. K and L have no task. From 28 to 30 December the missing `ASH` secret stopped the whole run; the owner has added it.
**Change:** `tennis-nightly.yml` passes only `ASH` and always collects `main`. The input `ash_accounts` stays accepted but unused, so an external cron that still sends it is not rejected.
**Lost:** WTA histories (B), weekly Elo (BT), player profiles (D) and the surface-speed report (M) are no longer collected by this job. B, BT and D were already refused.
**Unchanged:** limits of 30 calls a day and 960 a month, the guarded CDB import, the manual workflows, model and web.
**Not verified:** that API.SH accepts the new key. The check-only run 52797607509 confirmed its presence, without a provider call.
**Rollback:** revert this PR.
