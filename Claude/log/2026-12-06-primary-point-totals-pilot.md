# Primary TennisAPI point totals: private pilot

Routine completeness checks omit the four point-count denominators. This
manual-only pilot selects completed, uniquely identified ATP/WTA 250+
matches with NULL totals, checks already-stored stats, and uses the existing
whole-match parser. At most 24 calls use the existing shared quota guard.
Six consecutive misses stop early. Trusted private API usage is archived
and verified even when nothing stages, and known responses from this pilot
have a 24-hour cooldown; transport and quota errors never masquerade as
source misses. Conflicting first/second return components prevent staging.
Nothing is written to canonical CDB.
No cron, predictions, model or KPI changes.

Tests: point-totals planner, synthetic stage guards, provider parser suite.
Rollback: do not dispatch the optional workflow, or revert this PR.
Never make private input data public. No canonical rollback is needed.
The PR and manual entrypoints exercise the same runner-temp SQLite path.
Schema setup acquires the SQLite writer slot before its first DDL statement,
with cold and preinitialized parallel tests. This touches the private
telemetry spool only, not the shared quota or CDB writer.
