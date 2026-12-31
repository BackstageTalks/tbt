# United Cup singles belong to the offer

- **Why:** the 2027 season opens with the United Cup on 1 January. The provider keeps it in its own category (1705) that names neither ATP nor WTA, so the collector skipped every match: the canonical history has no United Cup match in 2023-2026 and the feed of 31 December has none for 1-3 January.
- **Change:** United Cup singles are read for ATP and WTA. The tour comes from the gender of both players; without it, from our own history when both players are known on one tour only. Country ties, doubles, mixed doubles and unproven pairs stay out. Selection treats these matches as the ATP or WTA main tour. Finished singles return to history, so issued picks can settle.
- **Unchanged:** model, thresholds, Davis Cup and Billie Jean King Cup rules, doubles, already issued picks. The 2023-2026 editions are not backfilled.
- **Test evidence:** `tests/test_united_cup.py` and the neighbouring scope, selection and provider tests and the full suite. No provider call was made, so the exact provider payload of 2027 is confirmed only by the first run after the merge.
- **Risk:** low to medium. If the provider sends no gender and a player is new to our history, the match stays out. One more category is read per day.
- **Rollback:** revert the PR.
