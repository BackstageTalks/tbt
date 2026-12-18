# 2026-12-18: tennis jobs run whenever the cron fires

**Change:** owner decision, hour windows removed from Raptor + API.SH and TDA. The one-run-per-Bratislava-day claim, per-account caps and never-resend rule stay. The mutual missing-report alert now accepts a report from today or yesterday, so it does not depend on the order of the crons.
**Tests:** tests/test_tennis_jobs.py, tests/test_tda_audit.py. **Risk:** a daytime manual run uses that day's run. **Rollback:** revert PR.
