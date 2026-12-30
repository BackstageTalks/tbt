# Matchstat January season rollover

**State:** PREPARED (draft only). Current daily orchestration pins the calendar year per run, so a January restart otherwise stops collecting the previous season. The 30 Dec collector reported 6,261 snapshot candidates and exhausted 450 attempts; at least 5,811 snapshot candidates were not attempted. This is not a forecast of the remaining queue.

**Change:** Pin the Bratislava calendar date once. Odd January days collect the current season, even January days the preceding season; February onward collects the current season only. One collection child per ordinary run, unchanged 50 attempts per key, existing guarded import and all-year archive build. Build-only still dispatches no collect. The prior season's eligibility can change and completion is not inferred.

**Tests:** Five offline tests exercised the actual orchestration shell over 39 calendar/skip paths with fake clock and GitHub commands. Existing static cap and year pin checks pass. The unchanged collector classes with fake HTTP accepted 450 attempts (nine keys × 50) and refused attempt 451. Full hosted CI/review pending; no live provider calls, workflow dispatch or canonical data mutation.

**Risk:** January intentionally allocates 15 days to the prior year and 16 to the current year, so current-year enrichment is reduced during the transition; old backlog completion is not guaranteed. A failed or empty prior-year slot does not trigger a second collect. Changes do not affect the model, writer, or quota.

**Rollback:** Revert this PR to restore the previous calendar-year selector; leave the raw archives and CDB as they are. Owner approval required before merge.
