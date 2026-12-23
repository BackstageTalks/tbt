# 2026-12-23: bet365 break points from the Pulse archive into the CDB, daily reading

**Why:** about 1,850 ITF matches of the last 30 days have no break-point rate. The archive read on 22 December (5,993 matches) has it for both players.
**Change:** `scripts/pulse_breakpoints.py` and a new manual input `pulse_mode` of `cdb-staged-stats-import.yml`. The existing writer lock, prewrite backup, NULL-only write, readback and zero second run are reused. `pulse_results.py` now stops at the matches it read last time, so a daily run needs about 15 to 20 calls instead of 300. The first daily run ends at the archive already stored on 22 December.
**Rules:** both names, 36 hours, the first two sets and the games of each player must agree with exactly one CDB match. A value is used only above zero and when the CDB confirms that the player converted a break point, because 0 % can also mean that there was none. The stored number of breaks must give the rate for some whole number of break points, and every other stored form (legacy alias, exact counts, opponent's saved points) must agree, otherwise the value is skipped. If bet365 agrees with the CDB in less than 90 % of the checked matches, the run fails; with fewer than 100 checked matches it adds nothing.
**Local rehearsal (CDB and archive of 23 December):** 1,809 of 1,908 checked matches agree, 624 matches and 2,296 values would be added, all in 2026. Nothing was written.
**Precision:** the provider rounds to whole percent. Source, archive commit and precision are recorded per import in the private evidence release, not per value.
**Not changed:** model, picks, web, first-serve values (only 71 % agreement). No write happens on merge.
**Tests:** `tests/test_pulse_breakpoints.py`, `tests/test_pulse_results.py`, existing writer guards.
**Rollback:** revert; for data, restore the prewrite backup release of the import run.
