# GEMY / SETY: exact Over/Under total provenance

- #2103. Process each explicit market separately, allow a numeric line attached to its actual market container, and reject contradictions among price choices, outcome labels, and the parent line.
- Keep both sides in the same full-match, provider/book and observation scope. Distinguish the native outcome IDs from the parent source; do not cross-join different market objects. Support previously accepted unambiguous flat legacy pairs only within a sibling listing and exact scope. Conflicting complete pairs at one line are omitted, not picked by order.
- Local evidence: 129 focused tests pass, including market-only line, distinct native outcome IDs, cross-period/source/capture rejection, suspension, flat compatibility, and existing projection/PropLine tests. No provider requests or production changes. Existing issued data, selection thresholds, KPI, model, and CDB untouched.
- Review CI and coverage before release; risk is fewer accepted totals when payloads are ambiguous. Roll back by reverting the parser commit (no data migration).

- C-045 offline replay of identical nine synthetic inputs: main `91b1e3d` accepted 2 qualified pairs, previous draft `f43c4f8` also accepted 2, corrected branch accepted 5. The three newly accepted cases have nested selection IDs or a nonnumeric specifier with a separate verified numeric line. A conflicting cross-source flat pair accepted on main is still rejected. These are parser counts, not real offer coverage; no paired production input was verified. 46 focused tests passed. Baseline draft CI [47458735242](https://github.com/BackstageTalks/tbt/actions/runs/47458735242).

- C-045 tested code `091040429c82622a0f3de2ac700b2b10eecc37de`: 98 broader offline regressions passed. Hosted code-revision [CI run 47524817638](https://github.com/BackstageTalks/tbt/actions/runs/47524817638) was in progress when recorded; verify the current PR head independently before release.
