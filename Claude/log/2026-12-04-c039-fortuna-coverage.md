# C-039.E — Fortuna market coverage

- Issue #2094, base 145cb9574aab6200916475b49b3c9688f8c7c60f. Reparse existing checksum-bound captured Fortuna HTML and validate private scan inventory; no further page navigation or RapidAPI calls. Separate observed card types, open-price matches, unverified/unopened links by level. No quote/selection changes; SRL excluded. No changes to open #2054.
- Existing morning/evening capture emits a daily-target aggregate artifact and summary; counts are per capture, not a union or complete offer. First verified main-tour aces card uses a create-only private research marker, read-back verified, no CDB write; priced evidence separate.
- Tests: synthetic payloads all levels, dedup, corruption/unknown, open-price distinction, create-only marker/rerun. Local clone unavailable (DNS); full pytest and exact-head native change-note checker pending. No live market result claimed.
- Rollback: revert code; keep private historical marker as evidence.
