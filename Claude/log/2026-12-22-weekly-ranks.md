# 2026-12-22: weekly ATP and WTA ranking lists are collected again

**Why:** the serving model has 20 ranking features, and all of them have been zero in production. The pinned archives end on 8 June 2026 (ATP) and 21 September 2026 (WTA), and a list older than 14 days is ignored. The comparator artifact of 22 December holds no ATP player with a rank, and none of the 1,000 results and 80 upcoming matches in the feed had both ranks. In training 63 % of ATP and 53 % of WTA rows had them.
**Change:** `scripts/rank_weekly.py` stores every missing Monday list from the free Matchstat plan in private `tbt-data` (`research/tennis-jobs/rank-weekly/`), newest first. The last pinned list of each tour is read again once to compare both sources. `matchstat-daily.yml` starts it first, so it needs no new cron: about 200 free calls once, then nine a week. The job fails when the newest list is older than 14 days.
**Unchanged:** the model does not read these lists yet. That is a separate change after both sources are compared and the effect is measured. No CDB write, no paid call, no change of the offer.
**Evidence:** `tests/test_rank_weekly.py`, offline. The provider route follows its documentation and is not verified until the first run.
**Risk:** on the first day the statistics collection has about 200 fewer free calls. **Rollback:** revert the PR.
