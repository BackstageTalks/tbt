# Stop public CLV artifacts (urgent split from #2109)

- `propline-clv-pilot.yml` and `the-odds-clv.yml` uploaded raw snapshots and per-quote reports as Actions artifacts on the PUBLIC `tbt` repo. Both upload steps are removed; the private `tbt-data` archive written by the collectors stays canonical.
- The `push` triggers are removed so a code change cannot start a paid run on its own; runs come only from `workflow_dispatch` (existing publication-triggered dispatch is unchanged).
- Trade-off: if the private write fails 5 times, the runner copy is no longer uploaded anywhere (it was public). The verified-private gate before provider calls arrives with #2109.
- Only the workflow halves of #2109 plus the matching contract tests. CLV logic, graph and web changes stay in #2109 for full review. Existing artifacts are deleted separately.
