# 2026-12-16 — Tennis Abstract transport A/B parity
- User-requested one-shot comparison of direct ASH and RapidAPI, identical ATP and WTA players and parameters (limit 500, raw 0, career=true for WTA). At most two calls per transport. Reuse shared RapidAPI budget; no pooling, retries, or CDB access. Report counts and field names, no rows or credentials.
- BEFORE: both transports previously successful separately, parity not measured. AFTER: compare exact match identities, rows, both stats objects, order and pagination metadata. Distinguish sample parity from global equivalence.
- Offline self-test covers identical, changed stat, missing ID and duplicate rows. Run on isolated branch, no merge/deploy. Rollback: leave unmerged.

## VERIFIED result
- Run 49736479854, job 153214676891, tested revision 8b95c254e8827e1d6499cfa0fd8c13d45bd650d0: SUCCESS, offline selftest and change-log contract passed. Read-back of job logs: PARITY_FINAL all_data_equal=true.
- ATP Novak Djokovic: 500/500 match IDs, exact rows and both stats objects equal; WTA Aryna Sabalenka: 500/500 likewise. All compared metadata equal, next_offset=500 on both transports, zero differences. Two calls per transport, RapidAPI remaining 44, zero CDB writes. This confirms equality for these samples only; no second-page or other endpoint test. Prefer direct ASH for matches; no need to duplicate successful requests via RapidAPI. No merge or deploy. Log-only update does not trigger live test.
