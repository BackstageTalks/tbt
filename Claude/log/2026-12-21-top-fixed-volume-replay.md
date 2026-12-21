# TOP fixed-volume replay for #2505

**PREPARED** — Offline ranking comparison and published-pick segmentation. No production entry point.

- Design used observations through 30 November. The candidate rules and paired-bootstrap decision criterion were frozen in `b696f8412eb8b4a0f181b2f99e41615b09bcf1af` before the December run. A subsequent audit-only correction excludes unpublished records. Replay output matched the frozen run.
- **VERIFIED locally** — `PYTHONPATH=api python -X utf8 -m pytest -q tests/test_top_fixed_volume_replay.py tests/test_market_blend.py` passed (11 tests). Two December runs from the same downloaded assets returned the same replay: 17 archived days, 54 picks at odds ≥1.50 per variant, 50 settled. Baseline 33 wins, each alternative 34 wins on the same one replacement. Difference +2.0 pp, paired day-bootstrap 95% CI 0.0 to +6.7 pp. Neither rule passes.
- Reproduce with `python scripts/top_fixed_volume_replay.py <local-release-assets> --phase design` and `--phase holdout`. Input names come from `tbt-predictions-v1`. The workspace used these SHA-256 digests:

  | Asset | SHA-256 |
  | --- | --- |
  | ledger.json | `4b7ac08fbb8ca628dfcfa92e28a51d5d4816cb05b93ad95fea4aefac643058c1` |
  | selection_candidates_2026-10.json.gz | `367cc42a2aecbe60bf645fb6b981c1a940fa6ad17bfac53cfdd58688b9b0c7` |
  | selection_candidates_2026-11.json.gz | `6365492d0895aece232168b8d511f0b0370c54845af55441de7624a2998d09f7` |
  | selection_candidates_2026-12.json.gz | `3aedf02cead1099ff7fac74234d1a0a8c2cf8ca14d4014b35f91338b0c5a4c82` |

- Risk: a single daily snapshot and an incomplete archive eligibility proxy omit refreshes, historical selector state and some valid candidates. Treat the observed volume as relative and the segment audit as exploratory. No shadow gate passed. Rollback consists of removing this offline script, tests and log.
