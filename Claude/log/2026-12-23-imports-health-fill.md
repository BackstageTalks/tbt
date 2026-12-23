# 2026-12-23: imports survive a moving main, health check sees brackets again, no hopeless requests

**Imports:** the API.SH and daily Matchstat chains now repeat the dry-run when main changed during it, three times at most. Before, the API.SH batch of run 51300312400 passed its dry-run and was never written because main moved. The write still needs a dry-run of its own main revision; the guarded import is unchanged.
**Health:** since #2573 the public Match Status line had no bracket diagnostics, so the morning check reported an invalid report. The line now prints only the counters, the stop reason and error counts, no names, picks or IDs.
**CDB fill:** matches of events without statistics are no longer asked to the end. A run asks 20 of them and continues only if one has statistics. Run 51316539658 spent 1,087 requests on them with no result.
**Evidence:** a read-only check of the CDB for 2022 to 2026 found almost no unasked match left; the remaining gaps are verified empty answers.
**Unchanged:** quotas, crons, model, offer, canonical write path. **Risk:** if the provider adds old statistics later, they arrive slower. **Rollback:** revert.
**Tests:** `test_import_main_moved.py`, `test_match_status_private_log.py`, `test_empty_event_order.py`; full suite in the PR.
