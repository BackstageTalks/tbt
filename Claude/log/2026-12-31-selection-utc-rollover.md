# UTC rollover for read-only selection replay

Draft only. Earliest merge 2027-01-02. No automatic merge.

All three replays read 2026 and available 2027 selection snapshots and history.
Check bundle pins and each history year SHA before parsing rows. Cohort keys
and inventory use the UTC year and continue to exclude same-day matches.

Offline evidence on Windows with Python 3.12.10 - 63 tests passed across
test_historical_statistics_cohorts, test_selection_reliability_replay,
test_replay_top_ranked_morning and test_selection_vs_market. Includes
2026-12-31 23:59, 2027-01-01 00:01 and 2027-01-02 00:01 UTC, 2026 alone,
two-year gzip/Parquet and incorrect yearly hashes. No provider requests,
CDB writes, live release downloads or model changes.

Risk - more replay input and memory. Missing 2027 outcomes can leave
new snapshots ungraded. Invalid checksums stop replay.
Rollback - revert this PR to restore the previous year limits.
