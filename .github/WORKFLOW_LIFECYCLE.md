# GitHub Actions workflow lifecycle (21 October 2026)

## Operational policy

Keep distinct workflows only for recurring production orchestration, the CDB single-writer/identity/provenance controls, essential CI, live data refresh and import, model-training/shadow/promotion controls, and reusable manual maintenance.

A completed, run/date/SHA-pinned research experiment or emergency one-shot **must not remain as a permanent Actions entry**. Prefer reusable, parameterized `workflow_dispatch` handlers where appropriate. Do not merge or delete an actively referenced workflow without an explicit dependency review.

## Cleanup

Retired 42 historical workflows from `.github/workflows/`; retained 186. Historical definitions remain recoverable in Git before this change, on base commit `ad5fc135478f32c8d3ee21d23fd326cb82c68714`. No scripts, tests, data, source artifacts, canonical CDB assets, or provider quotas were changed.

The 2026-10-20 post-morning calibration handler still received a `workflow_run` event after its expiration even though it refused dispatch; it was retired. A fully SHA-pinned avatar emergency release produced skipped push runs; it was retired as well.

Production workflows such as `ci.yml`, `data.yml`, `morning-refresh.yml`, `match-status.yml`, `cdb-drive-inbox.yml`, `cdb-global-writer-validation.yml`, `data-hourly-quota-gapfill.yml`, `admin-training-worker.yml`, `protected-frozen-cdb-candidate.yml`, `activate-shadow-candidate.yml`, `ui-hotfix-deploy.yml`, and all generic provider-native CDB writers stay intact.

## Retired files

- `.github/workflows/audit-fix4-current-cdb-once.yml`
- `.github/workflows/blinq-api50-provider-event-id-proof-once.yml`
- `.github/workflows/blinq-atp1000-cc0-review-once.yml`
- `.github/workflows/blinq-atp195-cc0-review-once.yml`
- `.github/workflows/blinq-cdb-sofa-provider-id-spotcheck-once.yml`
- `.github/workflows/blinq-cdb-sofascore-wikidata-research-once.yml`
- `.github/workflows/blinq-cdb-source-identity-probe-once.yml`
- `.github/workflows/blinq-cdb2025-exact-id-hypothesis-once.yml`
- `.github/workflows/blinq-charting-13-cell-witness-once.yml`
- `.github/workflows/blinq-charting-cdb-context-recovery-once.yml`
- `.github/workflows/blinq-charting-cdb-crosswalk-once.yml`
- `.github/workflows/blinq-charting-cdb-field-gap-audit-once.yml`
- `.github/workflows/blinq-charting-cdb-field-gate-once.yml`
- `.github/workflows/blinq-charting-final-import-decision-once.yml`
- `.github/workflows/blinq-charting-native-cdb-once.yml`
- `.github/workflows/blinq-charting-rich-source-preflight-once.yml`
- `.github/workflows/blinq-deferred-source-archive-triage-once.yml`
- `.github/workflows/blinq-drive-cdb-gap-once.yml`
- `.github/workflows/blinq-drive-qa50-once.yml`
- `.github/workflows/blinq-oct12-cdb-exact-crosswalk.yml`
- `.github/workflows/blinq-oct12-three-cdb-identity-readback-once.yml`
- `.github/workflows/blinq-oct12-three-cdb-secondary-once.yml`
- `.github/workflows/blinq-private-drive-report-summary-once.yml`
- `.github/workflows/blinq-rejected-drive-evidence-once.yml`
- `.github/workflows/blinq-rejected-drive-private-verify-once.yml`
- `.github/workflows/blinq-rich-charting-cdb-null-once.yml`
- `.github/workflows/blinq-sackmann-current-cdb-source-value-once.yml`
- `.github/workflows/blinq-sackmann2025-cdb-readonly-once.yml`
- `.github/workflows/blinq-sofa50-native-id-once.yml`
- `.github/workflows/blinq-source-evidence-lake-once.yml`
- `.github/workflows/blinq-uploaded-crosswalk-recheck-once.yml`
- `.github/workflows/cdb-audit25-exact-once.yml`
- `.github/workflows/cdb-source-layer-upload-20261015.yml`
- `.github/workflows/deploy-avatar-fallback-isolated.yml`
- `.github/workflows/match-status-evidence-once.yml`
- `.github/workflows/one-shot-20261018-morning-recovery.yml`
- `.github/workflows/one-shot-20261020-post-morning-calibration.yml`
- `.github/workflows/one-shot-frozen-721-bootstrap.yml`
- `.github/workflows/one-shot-frozen-721-segments.yml`
- `.github/workflows/one-shot-frozen-721-unseen-overlap.yml`
- `.github/workflows/recover-orphan-cdb-lock-39130345960-once.yml`
- `.github/workflows/recover-orphaned-721-cdb-lock-once.yml`

## Retired one-shot request marker cleanup (2026-10-31)

Eight stale `.github/*-request.json` trigger markers were removed after
their paired one-shot workflow definitions were retired. These removals do not
delete historical runs or source code: both remain accessible in Git history.
Active daily ticks, scheduler triggers, deploy workflows, and any marker
still referenced by an active workflow were left intact.

## Retired one-shot request marker cleanup, batch 2 (2026-10-31)

Eight additional historical read-only/private research markers were retired after
verifying their paired workflow definitions were removed on 2026-10-21 and
none of the 206 workflows currently in `main` refer to their filenames.
No web assets, deploy configurations, importers, CDB history, model data or
provider quotas were altered. Original JSON values remain recoverable in Git
history. Removed markers:

- `.github/cdb-sofa-provider-id-probe-2025-request.json`
- `.github/cdb-sofascore-p12302-request-20261013.json`
- `.github/cdb-source-identity-probe-2025-request.json`
- `.github/cdb-source-layer-upload-20261015-request.json`
- `.github/rejected-drive-evidence-request.json`
- `.github/rejected-drive-evidence-verification-request.json`
- `.github/sackmann-cdb2025-readonly-request.json`
- `.github/source-evidence-lake-request.json`

Keep all active request/tick markers and workflow definitions. In particular,
an old-looking marker is not orphaned merely because its filename contains a
date; current workflow references take precedence.

## Recovery

To recover a specific experiment, inspect its file at commit `ad5fc135478f32c8d3ee21d23fd326cb82c68714` and explicitly reintroduce only the required logic after reviewing up-to-date CDB evidence, single-writer controls, API reserve, and dependencies. Do not resurrect old pinned writers wholesale.

## Telegram dated recovery retirement (2026-11-17)

Retired six date-locked November 3/4–5/5/6/10 recovery/replay and November 6 audit workflows after operator confirmed the external Telegram clock is reconfigured. Removed the three date-locked internal recovery HTTP routes and the unreachable November 3 push-delivery branch from the ordinary Telegram results workflow. Only the obsolete dated branch was removed; the ordinary results dispatch/ledger/reconciliation and November 9 historical safeguard remain unchanged. Historical request manifests, scripts, private Telegram receipts, and offline regression tests remain recoverable for audit. CDB, model, and PropLine/Fortuna scheduler aliases were outside that historical retirement scope. No provider or database writes are required by this code cleanup.

## Retired expired 2026-11-04 CDB one-shot entrypoint

The workflow `cdb-urgent-recover-20261104.yml` was tied to a hard UTC cutoff `2026-11-04T17:07:00Z`, and listened only to a push changing its own file, with no regular schedule or reusable workflow_dispatch handler. Its immutable old 2022/2026 partition digests and one-shot emergency dispatch are no longer an applicable current CDB repair procedure. Retire its Actions entrypoint; historical YAML and any CDB release evidence remain in Git history. Do not change `cdb-urgent-recover-20261106.yml`, protected recovery scripts, data, CDB writer or external schedules.

## Retired Telegram trigger markers (2026-11-27)

Removed the November 4–5 and November 6 recovery request manifests after their
dedicated workflow definitions were retired in 864ee1cf. Removed the November
17 morning parity deployment marker, whose commit activated the deployment by
message. No path references remained on the audited tbt and tbt-data main
branches. The three original manifests remain available in Git history.

A second batch removes 20 markers whose dedicated workflow definitions had been
retired in 53fb39fd and 925b6df7. Each marker was checked against the exact
historical workflow and for current references on tbt and tbt-data main.

## Retired exact one-shot Actions entrypoints (2026-12-14)

- `aces-mayo-original-shape-audit.yml`: PR-only, job restricted to the exact historical branch of merged PR #1465 (2026-11-08). The independent ongoing `ace-results-mayo-readback.yml` is unchanged.
- `cdb-2026-four-identity-triage.yml`: PR-only, job restricted to the exact historical branch of merged PR #1484 (2026-11-08). Preserve its exact YAML as an inert test fixture under `docs/retired-workflows/`; keep the offline safety test and script.
- `cdb-orphan-lock-recovery.yml`: manual-only, exact abandoned run 47691501983 attempt 1; the run is terminal and the current lock reference no longer matches the pinned SHA. The existing recovery script and its tests remain. Never restore an old pin for a new incident.

No recurring scheduler, reusable CDB writer, model or serving code changes. Historical workflow definitions remain available at bbbf6e6b6994dcada4d23849d1673dc6f415f965. Review full local dependency search on both repositories, external scheduler inventory and CI before merge; connector search alone is not exhaustive. Restore via revert if required.

## Retired idle entrypoints (2026-12-22)

- `ace-results-mayo-readback.yml`: 706 runs in 30 days, all skipped. Its jobs only accept two merged November branches or a commit tag nobody uses.
- `viac-es-odds-probe.yml` with its script and test: a one-time 8 November probe that still started after every morning offer (28 real runs in 30 days, no stored output, no consumer).
- `propline_nightly_cdb.py` with its test and `import_oct12_three_cdb_and_sidecar.py`: the writer of the retired PropLine night statistics and a finished one-off October import. No workflow calls either.

Definitions stay in Git at 86a995736ff8eeec46d5a32410ed74ef9461eef0.
- `nightly-data-maintenance.yml` with its request file: last real run 1 October; every scheduled run was skipped. `data.yml`, `environment-enrichment.yml` and the preflight still run its scripts, which stay. Nothing reads its `derived/nightly` output.
- `cdb-drive-inbox-after-training.yml`: opt-in retry, off since 5 November. `match-status.yml` still starts the guarded Drive import twice a day.

- `propline-nightly-closeout.yml` with its collector: on 22 December the evening board of the snapshots held all 1,494 quotes of its extra markets. Archives in `tbt-data/research/propline_closeout` stay. Its storage helpers live in `propline_archive.py`.

`telegram-offer.yml` stays: it alone delivers the Admin button for a one-off send. Only its idle GitHub schedule was removed.

## Retired finished one-shots (2026-12-22, second batch)

- `.github/workflows/721-identity-probe-readonly.yml`
- `.github/workflows/blinq-bp-opponent-2023-24-guarded.yml`
- `.github/workflows/cdb-urgent-recover-20261106.yml`
- `.github/workflows/clv-linkage-audit.yml`
- `.github/workflows/current-model-top-readonly.yml`
- `.github/workflows/livetennisapi-public-sample.yml`
- `.github/workflows/most-aces-roi-readonly.yml`
- `.github/workflows/tennisapi-contract-live-probe.yml`
- `.github/workflows/trust-evidence-readback.yml`
- `.github/workflows/wimbledon-research.yml`

None ran in the 30 days before removal, and nothing in tbt or tbt-data starts them.
Three request markers used only by them went too. Scripts and imported data stay.
Definitions stay in Git at 23fd13a2e96614f715fb627225a4d7655da04e79.

## Retired finished importers (2026-12-23)

- `.github/workflows/offline-uploaded-history-enrichment.yml`: last real import 10 October.
- `.github/workflows/kaggle-hwaitt-history-enrichment.yml`: last real import 15 November.
- `.github/workflows/offline-uploaded-odds.yml`: last real import 7 October.
- `.github/workflows/verify-usopen-serve-sidecar.yml`: last real import 10 October.

Their four request markers went too. Until now a PR touching a shared script still started
their dry runs of 7 to 12 minutes. Scripts, their tests and imported data stay.
Definitions stay in Git at 84d90a08cde73eff07d4b4bd1b184acc97b06545.
