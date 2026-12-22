# Manual API.SH: select one account and request ceiling

In **Actions → BlinQ API.SH · ručný zber → Run workflow**, select a configured API.SH account and enter a ceiling from 1 to 30. The default is 30. `ash:main` is ATP history, `ash:B` WTA history; the other keys retain their configured uses. Keep **check_only** on to see the effective ceiling with zero provider calls.

Collection uses the lower of the chosen ceiling and available daily/rolling quota. Existing claims, account cooldowns, nightly schedules and key routing are unchanged. Responses go only to the existing private provider archive. This workflow does not import into CDB, and does not change the existing scheduled or guarded import paths.

## Test evidence

- `PYTHONPATH=api:scripts:. python -m pytest -q tests/test_tennis_jobs.py tests/test_apish_manual_workflow.py tests/test_apish_priority.py tests/test_apish_budget_replay.py tests/test_apish_cdb_batch.py`: 86 passed offline with synthetic responses and storage. Covers input boundaries, one-account routing, quota clipping, check-only invocation, and archive-only isolation.
- Parsed the workflow YAML and ran `bash -n` on every shell step. The [GitHub CI run](https://github.com/BackstageTalks/tbt/actions/runs/51069946470) and [lock-contract check](https://github.com/BackstageTalks/tbt/actions/runs/51069946648) passed for code revision `ba23685`. This follow-up changes this note only. No live dispatch, provider calls, or production run was performed.

## Risk

Explicitly unchecking `check_only` can spend the selected key's quota and consume its existing same-day manual claim; it also reserves the shared collection slot while running. The ceiling remains bounded by the daily and rolling ledgers, cooldowns and available work. All stored responses use the existing private provider archive; the job never writes to CDB.

## Rollback

Disable only **BlinQ API.SH · ručný zber** in GitHub Actions to stop new dispatches, or revert this PR's merge commit to remove the new workflow and CLI option. Leave the existing scheduled workflows, private archives and quota ledger intact. Rollback cannot undo API calls already sent or restore spent credits.
