# GEMY / SETY: exact Over/Under total provenance

- #2103. Process each explicit market separately, allow a numeric line attached to its actual market container, and reject contradictions among price choices, outcome labels, and the parent line.
- Keep both sides in the same full-match, provider/book and observation scope. Distinguish the native outcome IDs from the parent source; do not cross-join different market objects. Support previously accepted unambiguous flat legacy pairs only within a sibling listing and exact scope. Conflicting complete pairs at one line are omitted, not picked by order.
- Local evidence: 129 focused tests pass, including market-only line, distinct native outcome IDs, cross-period/source/capture rejection, suspension, flat compatibility, and existing projection/PropLine tests. No provider requests or production changes. Existing issued data, selection thresholds, KPI, model, and CDB untouched.
- Review CI and coverage before release; risk is fewer accepted totals when payloads are ambiguous. Roll back by reverting the parser commit (no data migration).
