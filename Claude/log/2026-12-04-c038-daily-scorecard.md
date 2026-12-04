# C-038.2 — Daily aggregate scorecard

- Issue: #2089. Base: 145cb9574aab6200916475b49b3c9688f8c7c60f. Reuse C-031 (#2069) manifest-bound computation; add separate TOP/VALUE/LOCKS 7d, 30d and all-time aggregate metrics (no change to approved 90-day gates).
- After the existing morning pipeline settles and writes the local ledger, the scorecard and artifact upload are non-blocking; explicit warning on failure. No RapidAPI calls. Only aggregate values and criterion statuses in the artifact; no publication-level data.
- Tests: synthetic windows, unit stake ROI, Wilson, category mapping, void/pending/conflicts, manifest mismatch, summary/privacy and workflow ordering. Local clone unavailable (DNS); exact-head full CI and native change-note checker required before review/merge. No execution result claimed yet.
- Risk: incomplete or incompatible ledger yields NOT_MEASURED or visible warning, never fabricated values. Rollback: revert this PR; no production data/model change.
