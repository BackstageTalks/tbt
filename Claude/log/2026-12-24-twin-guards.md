# CDB duplicates: open editions, lost values and the first rule

- Change: a pair stays when prize levels differ (any letter case), when an edition number is on one side only or differs, and when removing a row would lose part of an odds or venue block, an unknown context block, a match format, or a rank whose provenance the kept row already claims.
- Change: the first rule (same IDs and week) needs the same proof as the second one: event, round, edition, equal sets, one legacy candidate and a valid winner.
- Why: cases reproduced by an independent review of #2666 and #2667.
- Evidence: read-only run of the full plan on the CDB of 24 December. 7,818 removals (was 7,928), all from the score rule and all with equal stored sets. Kept: 110 editions, 75 market blocks, 4 unknown blocks, 3 formats, 2 ranks. The first rule plans 0.
- A missing prize level alone does not keep a pair: 6,728 kept rows name the event like "Antalya, Singles Main, M-ITF". Base rate on native rows of the same six years: of 1,752 repeat meetings within 8 days, 23 had equal sets, the same winner and a compatible round at another event.
- Not moved, kept in the private evidence: `best_of` = 3 (7,159 rows, the model reads a missing format the same way) and ranks without provenance (5,598 and 4,442 values, stripped by `_enforce_rank_provenance` before any feature).
- Risk: none for data, planner only. The old request file with mode=write is untouched. A sharp run needs the owner's separate consent.
- Rollback: revert this commit.
