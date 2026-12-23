# 2026-12-23: a removed duplicate no longer takes odds, venue or proven ranks with it

**Why:** the duplicate removal of #2637 moved statistics only. Some removed rows alone hold match odds, venue or a rank with point-in-time proof, and in 567 pairs the two rows disagree on aces or double faults.
**Change:** `scripts/cdb_twin_context.py` moves `_tbt_market_history`, `_tbt_match_winner_odds`, `_tbt_environment` and `_tbt_rank_provenance` with its ranks into empty places of the kept row, turned to its player order. Write and readback check every rank and context cell. The write gate needs the exact new counts, so an old request cannot start a write.
**Ranks:** a claim is moved only if it stays true. 54 qualifying matches started before the date of the ranking list and 2 kept rows have another rank; these stay in the evidence.
**Conflicts:** nothing is overwritten. The private evidence keeps both values of every differing statistic, all statistics of the removed row for the 567 pairs, all its ranks and unmoved context.
**Which source is right:** the native provider's own point-by-point count (points + games - tie-breaks) was compared with the totals that each row's serve rates allow. Of 567 pairs it supports only the removed row in 389, only the kept row in 5, both in 149, neither in 10, and 14 cannot be checked. The test checks serve rates, not each ace. A correction of the kept rows is a separate step.
**Plan from the CDB of 23 December 18:09 UTC (986,680 matches, November filled):** 8,885 removed (2016: 80, 2022: 2,070, 2023: 3,056, 2024: 2,282, 2025: 922, 2026: 475), 8,243 statistics, 137 context values (80 venues, 21 market histories, 12 match odds, 24 rank proofs) and 46 ranks moved. Local write and readback verified, second run zero.
**Stricter event rule:** only the part of a tournament name before the first comma counts, so a shared country cannot prove an event. No planned pair relied on that; 18 correct pairs now stay.
**Unchanged:** the write request, model, picks, crons. Merging writes nothing.
**Tests:** `tests/test_cdb_twin_context.py` and the existing duplicate tests; the PR runs the full dry-run.
**Rollback:** revert; for data, restore the prewrite backup release.
