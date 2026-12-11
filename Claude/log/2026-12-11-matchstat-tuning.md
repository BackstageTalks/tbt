# Matchstat tuning (#2160)

- Pairing: an existing CDB value differing only slightly (≤2 counts, ≤0.12 rate) no longer quarantines the whole identity-confirmed match; existing values are still never overwritten. Offline replay on today's CDB: 854 → 884 matches, 7 129 → 7 282 new values; gross conflicts (18) stay quarantined.
- Collector: when the current season's completed editions are exhausted, it continues with the previous season in the same run (`--fallback-years 1`), so the free daily calls are not left unused.
- Unmatched 531 draws: mostly early rounds/qualifying absent from CDB (only one player found nearby); NULL-only policy does not insert new matches.
- Tests: 6 unit tests. Rollback: revert this PR.
