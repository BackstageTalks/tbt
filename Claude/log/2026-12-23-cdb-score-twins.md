# 2026-12-23: remove matches stored twice under two player IDs

**Why:** some players have both a legacy `hist-js` ID and a native ID. The existing duplicate rule needs identical player IDs, so the same match stayed in the CDB twice, up to days apart. In 2022 to 2024 the legacy copy usually carries the earlier date, so a result can enter player history before the same match is used as a training example.
**Change:** `cdb_dedupe_score_twins.py` adds a second rule to the existing guarded removal: tour, both full names, winner, games of each player, round, tournament place and dates of one edition must agree with exactly one native match. Statistics missing on the native row are moved first. The proven legacy to native player links are stored in the private evidence release, because the removed row is their only proof.
**Local plan, CDB of 23 December:** 8,903 rows removed (2016: 80, 2022: 2,070, 2023: 3,058, 2024: 2,298, 2025: 922, 2026: 475), 851 values moved, 1,781 player links; verified after the write, second run zero. 75 ambiguous pairs, 316 with an unproven round and 1,719 with an unproven tournament stay.
**Model effect:** not proven. A wider experiment (11,089 rows removed and about 3,000 player histories joined, history from 2008, no weekly ranks, two seeds) on 67,382 matches from June 2026 gave accuracy 70.86 % to 70.90 % (+0.05 points [-0.09; +0.18]) and log loss -0.0004 [-0.0008; 0.0000]. This is a data repair, not an accuracy gain.
**Unchanged:** the write request file, so merging writes nothing; model, picks, crons. Player IDs are not rewritten: the publication guard forbids it, and joining the histories is a separate step.
**Loss:** ranks held only by a removed row are not copied.
**Tests:** `tests/test_cdb_dedupe_score_twins.py`, `tests/test_cdb_dedupe_hist_js.py`; the PR runs the full dry-run with readback.
**Rollback:** revert; for data, restore the prewrite backup release of the write run.
