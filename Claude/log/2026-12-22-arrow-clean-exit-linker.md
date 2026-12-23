# 2026-12-22: offline linker no longer fails while Python shuts down

**Why:** same pyarrow abort as #2578, now seen in `link_offline_serve_return.py`: one full test run
failed with "terminate called without an active exception" after the linker had finished.
**Change:** it leaves through `_clean_exit.run`. Every exception inside `main()` still fails.
**Unchanged:** linking rules, output, CDB, workflows.
**Evidence:** offline tests. The crash is rare: 25 repeats without the fix did not show it again,
so repeats cannot prove the fix here; the exit path is the one tested in `test_clean_exit.py`.
**Rollback:** revert the PR.
