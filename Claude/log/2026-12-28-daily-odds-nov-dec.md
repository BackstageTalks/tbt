# 2026-12-28: write the daily odds of 23 November to 27 December 2026 into the CDB

**Why:** the CDB has no market price for any match since 23 November. The planned player strength from past odds needs them.
**Change:** the guarded import request names the new source and the counts of dry run 52350215833: 10,151 matches. 3,734 are from 23 November on, 201 are older 2026 matches and 6,216 are 2021 and 2022 matches (almost all Challenger) that entered the CDB after the last import.
**Dry run:** full local write and readback verified on 1,046,847 matches, 0 existing values overwritten, 14 winner conflicts, 447 unusable prices and 43 rows without identity skipped. No provider calls.
**Policy:** only matches without a stored market history. Quote time is unknown for the daily files, so those values are marked `research_only_quote_time_unknown`; no model or offer change.
**Known check result:** the pull request replay expects the pinned archive to be a no-op. It now finds 297 matches that entered the CDB since the last import, so that check fails until this write is done.
**Safety:** merging starts the write under the CDB lock, with a backup and remote readback. If the counts changed since the dry run, the import stops before writing.
**Rollback:** restore the prewrite backup release of the run.
