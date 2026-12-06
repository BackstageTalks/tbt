# C-050: bounded fallback for an empty CDB statistics queue

- Evidence: run 47622398268 independently verified no new fields and zero primary, historical and extras attempts; the existing extras timing rule rejected the empty primary queue before 17:30 UTC.
- Existing historical step now records a same-run terminal reason after inspecting the inventory and reading back durable cooldown state. An early daytime run can request at most 50 existing extras attempts, ATP/WTA 250+ only, starting at 11:00 Europe/Bratislava, and only after primary empty-queue readback and matching evidence of no ready historical work. A stale, incomplete or ineligible receipt never grants a new allowance. The ordinary late path is unchanged.
- Single CDB writer, shared allowance, documented daily operating ceiling/reserve, retries/identity gates, stop times, nighttime protection and external cron are unchanged. No new endpoints, paid calls or CDB changes for this review.
- Local: 93 targeted offline tests passed (existing workflow/lock invariants, both production CLI paths with synthetic evidence, launch boundaries and invalid receipt/ITF scope). Full hosted CI and a natural-run CDB readback remain required; no production impact claimed.
- Rollback: revert this PR, restoring only the prior fallback gate and historical output. Do not change data, schedule, model or rollback manifests.
