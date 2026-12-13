Archive audit of 1 119 PropLine calls (Codex, 2026-12-13): detailed aces/DF/break-point stats exist only for Aug-Nov 2026 matches (Dec 0 %, May-Jul 0 %), so the recency-first queue spent 480 calls on players without data. Queue now counts only gaps from 2026-08-01 to now minus 21 days and orders by level-weighted gaps before recency. No change to keys, budget, NULL-only CDB import or read-back.

Offline tests test_propline_stats_harvest 13/13 passed, incl. new window/order test. Risk: misses data if PropLine backfills older months; adjust COVERAGE_START/LAG_DAYS. Rollback: revert this commit.
