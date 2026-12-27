# Adaptive API PRO day and night collection

Prepared for ordinary CDB fill parents. No deployment, paid provider requests,
writer changes, model change or change to hard limits. Explicit calendar jobs
and the verified night child retain their old paths.

- Count previously NULL model inputs filled per 100 paid statistics attempts
  and per 100 overall calls. Separate cache-only additions. Private event
  aggregates use tournament, season, tour and draw. Exclude event keys from logs.
- Read at most 12 recent immutable private fill receipts within 14 days from
  the first 100 releases. Check both asset digests, independent persisted totals,
  model count, repeat delta and spend. The existing follow-up receipt stays intact.
  Legacy or incomplete evidence gives no adaptive weight. The history lookup
  times out after 25 seconds and can fall back to default weights.
- Prefer productive tournaments within gap priorities. After at least 20
  attempts across two runs, scale the base tour weights between 0.75 and 1.25
  separately by day and night. Retain exploration, regular-before-ITF, hourly
  caps, morning protection and the calendar reserve. Upcoming feed players gain
  priority in the settled ITF queue within equivalent gap and day evidence.
- Hold a settled, already deferred event day after three misses and no hit
  until 14 days after a confirmed settled empty response. No retry marker is
  written for held rows. A positive day clears the hold. After two dry calendar
  blocks costing at least 60 calls together, halve the initial 10-day dry scan.
  New matches restore full continuation, subject to all existing limits.

150 local tests passed. Seven runner-dependent bash/jq cases skipped locally.
Offline day/night partition replays preserved candidate accounting across
2021, 2022 and 2026. A held candidate is not proof of a saved paid attempt.
Risk includes selection bias and delayed rare hits. Confirm model fields per
100 total calls, zero-tip safety and coverage on natural runs after rollout.
Set repository variable CDB_API_PRO_YIELD_DISABLED=true to disable the new
policy for subsequent jobs, or revert this commit.

Review against #2691 and merged #2710 retained the event-day recovery boundary
and added only separate discovery and recovered queue counters. Both count
yields, including interrupted requests, independently from charged calls.
Reject non-integer proof totals and malformed event pairs before learning.
170 offline tests passed across adaptive yield, deferred events, backfill,
quota skip, closeout, follow-up, gapfill and coverage. No provider traffic.
Revert the review commit to remove the new counters and receipt strictness.

Reserve up to six of twelve receipt lookups per publication window, rolling
unused slots to the newest remaining unique runs. Only validated phase labels
drive weights. Missing or malformed calendar counts cannot shorten a scan.
171 tests passed, including a burst of 16 daytime receipts and an overnight
child before two older night parents. Late publication may still affect
sampling. The 100-release metadata limit and 25-second timeout are unchanged.
