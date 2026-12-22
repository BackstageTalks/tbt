# #2205 Slovak sets and games shadow

The private handoff copies one matched Pulse SK match-total row alongside the
existing alternatives. The freeze requires both prices on the issued line from
the same book, provider event, market ID, capture and book start. Missing,
ambiguous, stale, cross-market and conflicting evidence is rejected. Unsupported
sources stay distinct from invalid SK contracts. No changes to the offer,
quotes, model, settings or provider calls.

Offline against 213eba92 plus this diff, 38 tests passed in test_point_sg,
test_sg_funnel, test_pulse_sk_offer, test_point_shadow_job and
test_point_shadow_daily. This includes SK games over and sets under through
compact, price_totals, handoff JSON and freeze, plus negative cases.
Missing provenance may still yield zero freezes. Check natural handoff, freeze
and persisted market read-back before closing. Revert this commit to disable
the new shadow path.
