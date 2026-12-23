# 2026-12-22: finished CDB import no longer fails while Python shuts down

**Why:** `import_cdb_staged_stats.py --mode verify` finished its work and then sometimes aborted
during interpreter shutdown: "terminate called without an active exception", exit code -6,
no Python frame, pyarrow 21 loaded. The caller reads that as a failed import or readback.
Locally 9 of 45 test loops failed. CI runs 50655411036 and 50633066913 failed in
the same family (`import_offline_linked_serve_return.py`); their logs do not show the exit
code, so the shared cause there is likely, not proven.

**Change:** both importers leave through `_clean_exit.run`: after `main()` returns, output is
flushed and the process ends with 0 without native teardown. Every exception and
`SystemExit` inside `main()` keeps its failing exit.

**Unchanged:** validation, readback, written data, workflows, provider calls.
**Evidence:** the same 45 loops after the change: 0 failures. Production effect not verified.
**Risk:** exit hooks no longer run after success; neither script registers any.
**Rollback:** revert the PR.
