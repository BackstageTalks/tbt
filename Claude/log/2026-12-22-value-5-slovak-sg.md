# 2026-12-22: VALUE gap 5 %, SETS and GAMES only with a Slovak price (owner decision)

**Change:** VALUE accepts prices up to 5 % apart (was 3 %). All other VALUE rules and the limit of 3 a day stay. The admin switches for SETS and GAMES now mean paused, or Slovak price only. A saved "not paused" previously opened every price source. The repository Variables of the same names no longer have any effect, `false` there used to open every price source too. The run also turns a `false` sent by an older API or the cached flags into Slovak price only. Saved values stay as they are, only their meaning for the run changes. Picks without a Slovak price continue in the private shadow.
**Not changed:** aces, most aces and double faults already prefer a Slovak line when a bookmaker offers one and otherwise keep their current rules.
**Evidence:** run 51120386143 had 21 of 23 priced matches over the 3 % gap and loaded both suspension flags as `false`. How many picks 5 % adds is not measured. No provider calls.
**Tests:** new `test_slovak_only_sets_games_20261222.py`, VALUE boundary at 4.8 %; full suite 8422 passed.
**Risk:** fewer SETS and GAMES on days without Slovak lines; the edge of VALUE at 5 % is unproven. **Rollback:** revert.
