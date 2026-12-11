# Matchstat daily – review fixes (#2160)

- Codex review on #2240: child runs are now identified by exact run title (`Matchstat collect|build c/b<run_id>` via new `corr` input / `run-name`; import uses its existing `Matchstat dry-run|write <sha>` title), not by timestamp alone.
- Empty batch is a clean no-op: build publishes no release and exits green; the orchestrator skips import when the release is absent. Non-empty batches keep the strict preflight.
- Dispatch stdout already went to stderr (P1) in the merged version.
- Tests: workflow security audit passes. Rollback: revert this PR.
