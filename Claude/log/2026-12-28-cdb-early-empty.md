# API PRO: ask again for 2026 matches that were asked too early

Owner request: use API PRO better for 2026. Checked read-only on the CDB of 28 December.

- Singles of 2026 with usable serve and return statistics: ATP 99.3 %, Challenger 98.8 %, WTA 98.2 %, WTA 125 97.5 %, ITF main draw 98.5 %. ITF qualifying 31 % (men) and 48 % (women), that is almost the whole gap of about 21,900 matches.
- 21,086 of them have the provider's verified empty answer. More calls do not change that.
- 860 were asked within a week of the match, some within hours. Such an answer waited 30 days and also counted as proof that the whole event day is empty.

Change: an early empty answer is asked once more a week after the match and is no proof for other matches. A final answer keeps its 180 days. The existing limits per event day, run and day stay. About 670 matches are due at once, later about 30 a day. **Whether they now have statistics is not known**, the first runs will show it.

Tests cover the week, the day between two questions and the final answer. No run started, no CDB write. Rollback: revert.
