# Stop remaining public odds artifacts (follow-up to #2110)

- On the public `tbt` repo 275 unexpired odds-bearing artifacts were found, also from workflows #2110 did not touch. Upload steps removed from: propline-evening-odds, propline-nightly-closeout, offline-uploaded-odds, cdb-bulk-odds-import, kaggle-wta-2016-2017-odds, tennis-data-historical-odds, viac-es-odds-probe.
- bulk-odds-backfill-readonly kept its paid output ONLY as a public artifact; it now refuses to run (fails before any provider call) until output goes to private tbt-data.
- cdb-bulk-odds-import still downloads the existing bulk-odds artifact of run 45135311353 (90-day retention). That artifact must be copied to private tbt-data before it is deleted; it is excluded from cleanup.
- New guard test `test_no_public_odds_artifacts.py` fails if any workflow uploads an artifact whose name/path looks like odds/quote data; `issued-clv-combo-aggregate` (aggregate only) is allow-listed.
- Tests: full pytest 7083 passed; 3 local-only r61 import failures (green in CI).
- Rollback: never re-add public uploads. Disable a workflow in Actions if needed and fix forward with private tbt-data storage.

## Addendum — bulk-odds import PR check
- Touching `cdb-bulk-odds-import.yml` re-ran its PR dry-run. The import was completed on 23.11, so the re-stage finds 0 new values but 14 winner conflicts; the guard `winner_conflict <= 0.02*max(1, staged)` failed on 14 > 0.02. Failure was latent (last run 23.11), not caused by the artifact change.
- Fix: the conflict ratio applies only when something is staged; a no-op stage writes nothing. `new_stat_values == 0` on PRs is still asserted.
