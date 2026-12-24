# CDB duplicates: other editions and partly filled blocks stay

- Change: a pair stays when the tournament names carry different prize levels (M15, M25) or edition numbers (Antalya 1, Antalya 2), and when the removed row holds an odds or venue value that the kept row lacks inside a block both have. Blocks are never mixed.
- Why: both cases were reproduced by an independent review of #2666.
- Evidence: read-only run of the full plan on the CDB of 24 December. The first rule (same IDs and week) plans 0 rows today, so all 8,008 came from the score rule. 2 pairs differ in the prize level, 75 would lose part of the market history. 3 more would lose that the match was best of five. The plan is now 7,928 removals; all have equal set scores. The only column not moved is `best_of` = 3 on 7,217 kept rows without a value; the model treats both the same.
- Not changed: the first rule still ignores tournament, round and sets. It plans nothing now and must not be used for new rows before it gets the same proof.
- Risk: none for data, planner only. The old request file with mode=write is untouched. A sharp run needs the owner's separate consent.
- Rollback: revert this commit.
