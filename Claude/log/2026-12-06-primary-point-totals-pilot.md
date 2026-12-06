# Primary TennisAPI point totals: private pilot

Routine completeness checks omit the four point-count denominators. This
manual-only pilot selects completed, uniquely identified ATP/WTA 250+
matches with NULL totals, checks already-stored stats, and uses the existing
whole-match parser. At most 24 calls use the existing shared quota guard.
Six consecutive misses stop early. Nothing is written to canonical CDB.
No cron, predictions, model or KPI changes.

Tests: point-totals planner, synthetic stage guards, provider parser suite.
Rollback: do not dispatch the optional workflow, or revert this PR.
Never make private input data public. No canonical rollback is needed.