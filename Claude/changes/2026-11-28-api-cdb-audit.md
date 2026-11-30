# API/CDB audit follow-up — 2026-11-28

Owner requested all six follow-ups. Scope: read-only coverage, shared-quota evidence, conflict research, historically useful collection, PropLine readback and evidence from the retired odds source, actual scheduled verification. No quota or production-model change; no weaker CDB quality gates.

## Observed evidence
- Current main at 575c0566ad417d8f7642e3fbba380e9d0c207b7d; run 46194503980 primary 0 paid calls / 0 gains / 0 candidates; historical cohort and diagnostic Azure storage unavailable. Run 46189397151 also failed Admin publication despite overall success.
- 65,459/66,691 quality-ready primary matches; 1,441 retry-not-due / 162 missing or conflicting event IDs among target-field gaps. Full ATP/WTA/BP census is a separate gate.
- 974,177 canonical rows confirmed by the 28 Nov collector; approved 24 Nov dedupe run 45490719990 independently verified 36,775 removals, 7,746 moved values, 0 unplanned changes, second run zero.
- 27 Nov run 46057600627: 500 BP calls, 284 empty, 216 conflict, 0 new values. 650 missing BP-rate candidates from rejected responses; no approval for partial import. Raw identity, count/denominator and source-method review required before any change to whole-response conflict gate.
- PropLine evening 46194456765: 1 call, 78 quotes, 0 exact aces pairs, 0 CDB writes, research readback only. Nightly 46194447997: 579 calls, 182 remaining at collector end, 24 batches, not proof of CDB import.

## Prepared changes
- Limit historical scope to 2016–2026; include newer BP gaps independently of primary lookback; ATP/WTA main tour precedes Challenger/WTA125; retain existing 500 BP cap without starving other cohorts. No budget increases.
- Record an incomplete historical state receipt before touching private Azure; fail closed if storage is unavailable. Preserve aggregate log evidence even when Admin publish fails. Separate statistics and extras paid-yield denominators while preserving legacy counters.
- Keep the existing read-only CDB audit and its output unchanged. Hourly diagnostics log and artifact contain only selected aggregate counters; the full receipt goes only to existing private Admin storage.

## Remaining gates
- CI and review, then actual post-merge scheduled run and independent CDB readback. Actual Azure media secret must be provisioned by an authorized operator; do not bypass cooldown storage or invent credentials. No new historical paid runs without that prerequisite.
- Full 14-day ledger including all consumers and real provider headers (not just hourly logs); current coverage audit; source-native conflict research from retained raw; Retired odds source archive and prior import evidence; preserve hold on unresolved identity/conflict. No claim of actual CDB gain from these changes alone.
