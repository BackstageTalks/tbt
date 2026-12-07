# 2026-12-07: align daytime collection cutoff with rollover

Owner approved 23:07 Bratislava winter time (22:07 UTC) instead of
22:30 CET (21:30 UTC). Use the existing rollover stop constant as the
single source of truth for the daytime history cutoff.

No change to the 22:09 UTC reset, universal 22:07–22:10 UTC pause,
global ceiling, ITF cap, provider reserve, pacing, morning/night
protection, locks or scheduling. The fixed UTC cutoff means 00:07 CEST
next local date in summer. The legacy orchestrator's bootstrap margin and
closeout dispatch policy stay unchanged; direct CDB AUTO eligibility uses
the updated central clock. No external scheduler settings changed.

Tests: update existing history eligibility and shared budget boundary
tests, verify both DST seasons, 22:06:59 allowed and 22:07:00 blocked
for all paid purposes. CI pending. Production deployment and real
collection remain unverified.

Risk: any caller holding a previously pinned cutoff keeps its original
deadline; deploy the new runtime before starting a new AUTO run.
Rollback: revert this PR only; no data restoration required.

## Follow-up after CI 47915358196 and deploy 47913784744

The first CI reported 38 failed, 7655 passed, 3 skipped. The remaining
closeout/writer/cohort/fallback fixtures were still supplying the old
21:30 UTC cutoff or old 21:15 bootstrap deadline. Update their exact
boundaries and preserve negative stale-cutoff coverage; no production
fallback eligibility or writer safety is weakened.

The first #2196 deploy again failed in the date-limited morning-offer
preflight. The private release metadata confirms the same December 7 feed
and ledger assets (updated 07:04:36Z and 07:09:57Z). Read-only audit
47895308960 used the same exact market-contract matcher as the production
freeze, but the exception additionally filtered immutable issuance day.
Align only the December 7 exception's counting predicate with that audit
and guard; keep exact approved 4 TOP / 28 aces / zero VALUE shape and
start checks. Add an aggregate rejection diagnostic and a legacy
contract regression test. The original freeze for other days, strict
confirmed snapshot day/Telegram fence, private candidate parity, and
publication cutoff are untouched. No private data mutations.

Production root cause is not yet proven by a successful replay; re-run
full CI, review this exact revision, and prove production budget GET and
actual CDB readback before claiming resolution. Rollback: revert this PR;
no CDB restoration necessary.
