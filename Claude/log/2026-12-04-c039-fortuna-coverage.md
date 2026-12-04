# C-039.E — Fortuna market coverage

- Issue #2094, base 145cb9574aab6200916475b49b3c9688f8c7c60f. Reparse existing checksum-bound captured Fortuna HTML and validate private scan inventory; no further page navigation or RapidAPI calls. Separate observed card types, open-price matches, unverified/unopened links by level. No quote/selection changes; SRL excluded. No changes to open #2054.
- Existing morning/evening capture emits a daily-target aggregate local JSON and job summary; counts are per capture, not a union or complete offer. First verified priced main-tour aces market uses a dedicated create-only private research marker, read-back verified, no CDB write; unpriced observed cards remain separate.
- Tests: synthetic payloads all levels, dedup, corruption/unknown, open-price distinction, create-only marker/rerun. Pre-review exact-head CI run 47431245088: SUCCESS, 7006 passed, 3 baseline skips; all 3 coverage tests passed. No live market result claimed.
- Rollback: revert code; keep private historical marker as evidence.

- Review: alert and persistent marker now require aces_priced_matches > 0 on ATP/WTA. Unpriced observations alone cannot trigger an archive write or alert. Separate priced marker path prevents legacy unpriced markers suppressing a real price alert. Coverage runs only on capture.outcome == success. Regression tests cover both conditions. The CI run above is actual evidence for the prior revision; revised exact-head CI must be checked before ready.
