# 2026-12-23: deciding set in best-of-five matches

**Problem:** when the provider sends no `best_of`, any three-set result was marked as a deciding set, so 3-0 became 1. In the CDB, 859 of about 2,000 checked best-of-five rows from 2023 to 2026 have a wrong flag (3-0 as 1, 3-2 as 0).
**Change:** `score.py` derives the flag from sets won. `feature_builder.py` reads the stored flag through the set count when a player won three sets.
**Not changed:** CDB rows, other statistics, the model file, selection rules. The features `deciding_set_advantage` and `deciding_set_known_both` can move slightly for players with these matches.
**Tests:** `tests/test_deciding_set_best_of_five.py`. **Rollback:** revert.
