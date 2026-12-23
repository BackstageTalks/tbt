# 2026-12-23: remove matches stored twice under two player IDs

**Why:** some players have both a legacy `hist-js` ID and a native ID. The existing duplicate rule needs identical player IDs, so the same match stayed in the CDB twice, up to days apart. In 2022 to 2024 the legacy copy usually carries the earlier date, so a result can enter player history before the same match is used as a training example.
**Change:** `cdb_dedupe_score_twins.py` adds a second rule to the existing guarded removal: tour, both full names, winner, games of each player, round and 14 days must agree with exactly one native match. Statistics missing on the native row are moved first. The proven legacy to native player links are stored in the private evidence release, because the removed row is their only proof.
**Local plan, CDB of 23 December:** 10,622 rows removed (2016: 81, 2022: 3,254, 2023: 3,150, 2024: 2,661, 2025: 991, 2026: 485), 865 values moved, 1,959 player links. 75 ambiguous pairs and 316 with an unproven round stay.
**Unchanged:** the write request file, so merging writes nothing; model, picks, crons. Player IDs are not rewritten: the publication guard forbids it, and joining the histories is a separate step.
**Loss:** ranks held only by a removed row are not copied.
**Tests:** `tests/test_cdb_dedupe_score_twins.py`, `tests/test_cdb_dedupe_hist_js.py`; the PR runs the full dry-run with readback.
**Rollback:** revert; for data, restore the prewrite backup release of the write run.
