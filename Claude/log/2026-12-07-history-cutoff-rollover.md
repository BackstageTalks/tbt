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
