# Sackmann season backfill (#2169) — draft

- Season selection and deterministic ordering for 22 tour/year scopes; 53 source match CSVs, skipping the two pilot WTA qualifying/ITF files.
- Preserve the standard exact-score admission, pinned archive, canonical quarantine and existing NULL-only staging.
- Remaining before review: workflow inputs, ancestor proof and publisher gate, automatic single-lock workflow, additional regression tests and CI. This draft must not be merged as-is.
- Tests added for coverage and ordering; execution not verified in this connector.
- No production workflow, model, KPI, cron or canonical data changes. Rollback: discard this unmerged branch.
