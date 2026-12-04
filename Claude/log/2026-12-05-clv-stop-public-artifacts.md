# Stop public CLV artifacts (urgent split from #2109)

- `propline-clv-pilot.yml` and `the-odds-clv.yml` uploaded raw snapshots and per-quote reports as Actions artifacts on the PUBLIC `tbt` repo. Both upload steps are removed; the private `tbt-data` archive written by the collectors stays canonical.
- The `push` triggers are removed so a code change cannot start a paid run on its own; runs come only from `workflow_dispatch` (existing publication-triggered dispatch is unchanged).
- Trade-off: if the private write fails 5 times, the runner copy is no longer uploaded anywhere (it was public). The verified-private gate before provider calls arrives with #2109.
- Only the workflow halves of #2109 plus the matching contract tests. CLV logic, graph and web changes stay in #2109 for full review. Existing artifacts are deleted separately.

## Test evidence
- Contract tests updated: `test_clv_routing_uses_hourly_propline_and_hourly_bounded_the_odds_consensus`, `test_clv_workflow_never_uploads_individual_quotes`, `test_workflow_is_hourly_bounded_and_publication_triggered` (assert no `push`, no `upload-artifact`, dispatch still present).
- Full local pytest: 7021 passed; 3 failures are a local import-path issue in `test_preproduction_r61.py` (missing `prepare_feed` module locally), unrelated and green in CI.
- Unverified until the next dispatched run: that collection still writes to tbt-data and the run shows no artifacts.

## Rollback
- Do NOT revert to re-add the artifact uploads; that restores the public exposure.
- If collection breaks, disable the two workflows in Actions (Disable workflow) and fix forward. If a runner-side recovery copy is ever needed, use a private tbt-data release (as in #2101), never `upload-artifact`.
