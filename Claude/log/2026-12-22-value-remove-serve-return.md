# VALUE: serve + return condition removed (#2204)

Owner decision 2026-12-22: the condition does not belong in VALUE. The code
default was already off (#2329), but a saved Admin switch still turned it on
in production (run 51093138880).

Change: the selector check, both Admin switches and the workflow variable are
gone. The private #2266 comparison existed only to measure the condition, so
its capture is removed too. Stored captures stay in the archive. Shadow keeps
one all-competitions VALUE variant without the condition under its existing
key. The older variant is labelled as the old rule and gets no new rows.
serve_return_edge stays on the prediction as data and decides nothing.

A refresh used to reject every Admin setting when one key was unknown. It now
drops keys this checkout does not know. Otherwise the old saved switch would
disable all other settings until the new API is deployed.

Unchanged: model, probability, odds, 3 % gap, depth, surface, competitions,
TOP, LOCKS, KPI, issued picks, CDB, provider requests.

Tests on 35074c29 (Python 3.11, PYTHONPATH=api:scripts):
- `pytest tests --ignore=tests/legacy -n 2`: 8388 passed, 4 skipped, 1 failed.
  The failure was test_cdb_dedup_restore_write.py, not touched here. Alone it
  passed 34 of 34 in three runs. Cause of the single failure not established.
- GitHub CI `checks` passed on the same commit.
- Not verified: effect in production. Needs a natural refresh after deployment.

Risk: weaker VALUE picks without serve and return data can qualify.
Rollback: revert this PR. The saved Admin value was not deleted.
