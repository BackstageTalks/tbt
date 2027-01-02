# Model confidence reads "Dôvera"

- **Why:** owner's request, with a screenshot of the GAMY table.
- **Change:** "Istota" is "Dôvera" (Czech "Důvěra") in the tables, match details, comparator notes and Admin shadow labels; German, Hungarian and Polish keep their translation under the new words.
- **Unchanged:** values and English "Confidence"; sentences in the terms and FAQ where "istota" means a guaranteed result.
- **Test evidence:** `tests/test_confidence_wording.py`, renders at 390 and 1280 px.
- **Risk:** text only. **Rollback:** revert the PR.
