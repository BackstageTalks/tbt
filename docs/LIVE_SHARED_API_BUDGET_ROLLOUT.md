# Shared Tennis RapidAPI quota — rollout

The RapidAPI plan is **15,000 requests per provider billing day**. BlinQ has a
**14,500 request global ceiling** and protects **500 requests (3.33%)**.
The provider day starts at **22:09 UTC**, as confirmed by the owner from the
RapidAPI dashboard on 2026-12-05. Bratislava displays 23:09 CET in winter and
00:09 CEST on the next local calendar date in summer.

The shared CAS ledger uses absolute five-minute buckets aligned to the reset,
not a rolling 24-hour limit or a calendar-day counter. Attempts at 22:08:59 and
22:09:00 fall in different provider days; paid requests are refused in the
universal safety pause **22:07–22:10 UTC**. The first permitted opportunistic
night dispatch is from 22:30 UTC.

| Purpose | Provider-day allocation |
| --- | ---: |
| LIVE Radar | 3,000 |
| Match Status | 2,500 |
| Refresh (including presentation enrichment) | 14,500 |
| History/backfill opportunistic ceiling | 14,500 |
| **Combined, hard** | **14,500** |
| **Provider reserve kept untouched** | **500** |
| **Provider plan** | **15,000** |

- Existing external scheduling remains authoritative. Match Status routes an
  eligible tick to the existing guarded orchestrator, with one night slot per
  provider day and no competing native GitHub scheduler. Keep Auto API 21:30 SK
  as the final scheduled closeout, not a second night collector.
- The night history sub-ceiling is 10,000 cumulative in the shared ledger, and
  it must leave 4,500 shared requests for morning and daytime. It
  stops by 04:00 Bratislava, never after 03:00 UTC. In summer it stops by 02:00
  UTC. This cap is within the shared allowance, not an additional allocation.
- Opportunistic history waits through morning. After 05:15 Bratislava, daytime
  dispatch also requires a verified same-day morning publication receipt.
  Post-publication history works on eligible missing data and is stopped by
  22:07 UTC (23:07 CET / 00:07 CEST next local day), at the start of the unchanged rollover pause. Neither a green generic workflow nor a stale offer opens daytime.
- Each actual billable attempt, including retries, is reserved atomically before
  HTTP. Never refund uncertain requests or bypass the independent 6/s maximum,
  provider-header floor, writer lock or identity guards. Fail closed on missing
  ledger or unknown provider headroom.

Runtime clock: `api/tbt/providers/quota_clock.py`. Shared accounting, reserve,
purpose limits and distributed pacing are enforced in
`api/tbt/providers/shared_budget.py` and the runtime provider client.

## Cutover and rollback

Do not run old and new writable runtimes against the same budget row.
An old writer may have pruned earlier portions of the new provider day at the
former reset. Keep all paid consumers quiesced until the runtime and scheduler
agree on the same budget window and the next actual provider reset has started.
Read back canonical ledger window, exact next UTC reset and provider headroom
from existing production evidence. Never manually zero the ledger or refill a
second time. No scheduler activation or paid validation is part of the PR.
If rollout or rollback cannot prove the true day and spend, keep collection
paused. A code revert alone is not safe accounting rollback mid-cycle.
