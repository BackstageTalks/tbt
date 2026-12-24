# CDB duplicates: equal set scores are now required

- Change: the second duplicate rule (`cdb_dedupe_score_twins`) plans a removal only when the stored set scores of both rows are equal; rows without the first two sets on both sides stay.
- Why: an independent review showed two different meetings of the same players with equal total games (16:13) that the old rule would treat as one match.
- Evidence: read-only run on the CDB of 24 December, six years. Of 8,995 pairs the old rule planned, 8,008 have equal set scores, none has different ones and 987 lack them on one side. The new rule plans exactly the 8,008.
- Risk: none for data, this is a planner. Nothing was written or removed; a sharp run still needs the owner's separate consent and a verified backup of the six partitions.
- Rollback: revert this commit.
