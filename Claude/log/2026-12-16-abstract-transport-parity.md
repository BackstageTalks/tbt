# 2026-12-16 — Tennis Abstract transport A/B parity
- User-requested one-shot comparison of direct ASH and RapidAPI, identical ATP and WTA players and parameters (limit 500, raw 0, career=true for WTA). At most two calls per transport. Reuse shared RapidAPI budget; no pooling, retries, or CDB access. Report counts and field names, no rows or credentials.
- BEFORE: both transports previously successful separately, parity not measured. AFTER: compare exact match identities, rows, both stats objects, order and pagination metadata. Distinguish sample parity from global equivalence.
- Offline self-test covers identical, changed stat, missing ID and duplicate rows. Run on isolated branch, no merge/deploy. Rollback: leave unmerged.
