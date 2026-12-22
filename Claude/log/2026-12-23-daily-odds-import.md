# 2026-12-23: write the daily odds of 2021 to February 2024 into the CDB

**Why:** odds of 1,152 days were collected and stored privately in run 51162709638. The CDB has no market price for most of these matches.
**Change:** the guarded import request names the new source and the counts of dry run 51192733048: 64,751 matches in 2021 to 2024.
**Dry run:** full local write and readback verified on 985,046 matches, 0 existing values overwritten, 14 winner conflicts and 431 unusable prices skipped. No provider calls.
**Policy:** only matches without a stored market history. Quote time is unknown, so the values are marked `research_only_quote_time_unknown`; no model or offer change. The read-only segment backtest now skips prices without a quote time.
**Safety:** merging starts the write under the CDB lock, with a backup and remote readback. If the counts changed since the dry run, the import stops before writing.
**Rollback:** restore the prewrite backup release of the run.
