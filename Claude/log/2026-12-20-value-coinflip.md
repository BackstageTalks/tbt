# 2026-12-20: VALUE only for coin flips (owner decision)

**Change:** VALUE needs both prices within 3 % of each other (was 15 %) and issues at most 3 a day. Unchanged: model at least 60 %, odds above 1.80, data depth 0.50, three surface matches each, the admin competition list and price-integrity checks. Older selector tests pin the previous rule with a fixture.
**Evidence (read-only):** priced singles after 15 Oct, gap at most 3 %, model at least 60 %: 107 picks, 55.1 %, flat ROI +1.3 % (day-bootstrap CI −16.8 to +20.1); break-even near 54 % at about 1.84. The threshold was chosen after looking at several, so the new sample decides; pre-registered in #2508.
**Risk:** few VALUE picks (about 2 a day) and an unproven edge. The owner hides VALUE on the web while it is measured. **Tests:** new `test_value_coinflip_20261220.py`; selector suites. **Rollback:** revert.
