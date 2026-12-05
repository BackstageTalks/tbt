# C-046: civil-time safe TennisAPI budget and staged collection

- Owner confirmed fixed 22:09 UTC provider reset on 2026-12-05 from RapidAPI dashboard. This replaces the earlier instruction to wait for logs before implementation; full runtime validation follows a controlled cutover. Bratislava display: 23:09 CET, 00:09 CEST next local day.
- Same 15,000 provider limit, 14,500 shared ceiling, 500 protected, and 6/s distributed rate. The budget day rolls at 22:09 even though API calls fail closed for 22:07–22:10 UTC. No duplicate epoch depending on DST or midnight.
- Existing external Match Status and final Auto API 21:30 SK triggers stay authoritative. First night launch at/after 22:30 UTC, one provider-day slot, cumulative history bound 5,000 across midnight and shared retries. Protect 04:00 SK (at latest 03:00 UTC) through morning; after 05:15 SK require exact same-day morning receipt for daytime opportunistic/ITF collection. Last request deadline 21:30 UTC.
- No changes to RapidAPI/cron-job.org settings, no deployment, scheduled run or paid requests for validation. Code-only draft. Confirm readiness on exact CI and Claude review before separate activation.
- Rollback: pause paid consumers and require a verified consistent writer epoch and actual provider balance on recovery. Old writers prune at their old boundary, so mixed revisions or a mid-cycle restart can undercount; never reset counters or blindly revert while paid workers are active.

## Addendum (Claude) — repository contract
- CI `audit_repo_contract.py` failed: data-hourly-quota-gapfill.yml lost the native-schedule cutover guard. Restored `github.event_name != 'schedule' || vars.BLINQ_NATIVE_SCHEDULES_ENABLED == 'true'`, the same behavior as main: native cron runs only if that variable is true; external crons remain the normal trigger. The matching assertion in test_hourly_api_90_workflow.py now checks the guard.
- Local: contract audit PASS; hourly/workflow/contract tests 690 passed.
