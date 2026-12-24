# CDB duplicates: open editions, lost values and the first rule

- Change: a pair stays when prize levels differ (any letter case), when an edition number is on one side only or differs, and when removing a row would lose part of an odds or venue block, an unknown context block, a match format, or a rank whose provenance the kept row already claims.
- Change: the first rule (same IDs and week) needs the same proof as the second one: event, round, edition, equal sets, one legacy candidate and a valid winner.
- Why: cases reproduced by an independent review of #2666 and #2667.
- Change: both tournament IDs must be proven to be one edition: each covers at most 14 days in the partition, they belong only to each other, at least three matches link them, and matches of one round are at most 3 days apart. Otherwise the pair stays.
- Change: a pair stays when the kept row lacks the surface or states another one, or when a status is not completed or finished. Lists count as held only when every removed element is there. The first rule refuses a value it cannot move.
- Change: the court material and indoor or outdoor are compared separately, using the stored columns and the nested provider facts. A known setting must be equal on the kept row, an unmarked court is unknown and never outdoor, and a row that contradicts itself is refused.
- Change: a pair stays when only the kept row says indoor. ITF pages show outdoor editions that this source calls indoor (Aldershot 2022, Tulsa and Malibu 2023, 34 pairs).
- Evidence: read-only run of the full plan on the CDB of 24 December. 6,157 removals (was 7,928), all from the score rule and all with equal stored sets. Kept: 584 surfaces, 515 unproven halls, 576 without a proven edition, 110 edition names, 67 market blocks, 3 unknown blocks. The first rule plans 0.
- Every column was compared. What the kept rows lack is only `best_of` = 3 (5,681) and ranks without provenance.
- A missing prize level alone does not keep a pair: 6,728 kept rows name the event like "Antalya, Singles Main, M-ITF". Base rate on native rows of the same six years: of 1,752 repeat meetings within 8 days, 23 had equal sets, the same winner and a compatible round at another event.
- Not moved, kept in the private evidence: `best_of` = 3 (5,681 rows, the model reads a missing format the same way) and ranks without provenance (4,426 and 3,499 values, stripped by `_enforce_rank_provenance` before any feature).
- Risk: none for data, planner only. The old request file with mode=write is untouched. A sharp run needs the owner's separate consent.
- Rollback: revert this commit.
