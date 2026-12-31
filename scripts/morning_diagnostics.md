# Private morning diagnostics

All switches below are independent and inactive unless explicitly approved and set to true.
No diagnostic authorizes publication, changes the live model, increases a provider budget
or replaces an existing delivery check.

- TBT_PRIVATE_RECEIPT records allowlisted effective inputs after the last Admin override.
  It stages a file in the runner temporary directory. The later check compares the pipeline
  candidate with the prepared serving feed and stores a create-only receipt in private media
  storage under admin/offer-receipts, keyed by run and attempt. A cached response is degraded.
  A non-morning HTTP response is labelled response because it may contain no overrides.
  A missing receipt is an evidence gap. A prepared receipt alone does not establish delivery.
- TBT_MORNING_EVIDENCE adds per-row reasons and a fixed LOCKS challenger probability to
  the existing private morning candidate archive. VALUE never gets a challenger probability.
  Rows omitted by the existing memory guard cannot be reconstructed as negative decisions.
- TBT_PULSE_PAGE_EVIDENCE adds response times and counts by page to existing private archives.
  A partial board cannot establish a missing price. Keep the original age of retained rows.
- BLINQ_STRICT_PULSE_IDENTITY applies to the optional extended closing archive only.
  It requires one exact issued sample, distinct frozen native identities and exact names
  in either order. No guessed alias is evidence. Missing identity reduces measured coverage.
  Retain the independent actual-start requirement for strict CLV.

## Offline validation

Use the repository Python environment with api and scripts on the import path.
Pass only private, locally verified release exports. Keep every generated report private.

- python scripts/morning_diagnostics.py ROOT FIRST LAST uses inclusive ISO dates and
  requires input hashes from the release manifest. Check missing and unrestorable
  days separately. Reconstructed comparisons are exploratory. Verify that every
  expected monthly partition is available before interpreting coverage.
- python scripts/ace_contract_report.py ROOT excludes pushes and voids from graded hit
  rates and only reports ROI on supported, exact, named domestic O/U contracts.
  Most-aces confidence is a distinct metric. Missing provenance never implies zero ROI.
- python scripts/offer_operations.py RUNS --receipts RECEIPTS --readback RUN ATTEMPT LOG
  accepts local JSON run exports (repository to arrays of id, workflow path, creation UTC,
  conclusion, event, attempt and revision), an array of private receipts, and repeated
  worker logs from the matching run attempts. Obtain logs from trusted GitHub runs.
  Cross-check the prepared file digest with the existing verified serving readback.
  Later green jobs alone cannot establish recovery. Message delivery needs separate evidence.
  Static workflow references cannot rule out external dispatch. Never delete on age alone.
- python scripts/profile_offer_start.py --channel msedge --pairs 5 compares the original
  page and a temporary in-memory change to the admin stylesheet. Only local assets are served.
  Test signed-in pages and production metrics separately before any UI decision.

## Prospective LOCKS comparison

Only issued prices in [1.20, 1.49] qualify. Count excluded bands separately.
Use the release groups for acceptance, never the pooled current group or other.
Pin the full build identifier separately before the first day. Recheck the planning
variance before committing to a window. The following is a proposal only.

Proposed fixed analysis window is 210 consecutive calendar days beginning on the first
full local day after approved activation. Record the start, end, serving version and
commit before activation. Do not select the best interim date. Require at least 165
graded morning clusters on the same serving version. Otherwise report insufficient data.
The planning approximation targets 90 percent marginal power at two-sided 5 percent
for changes of 0.015 in log loss and 0.004 in Brier, assuming comparable day variance.
Report frozen rows separately from historical reconstruction. Use the fixed issued side,
the depth-adjusted baseline, strict paired prices and the fixed blend. Compare 10,000
paired day resamples. Both upper bounds must be negative and absolute calibration bias
must not worsen. Check cohorts by source, version and competition. Confirm identical
issued picks, days and returns before any owner decision. No automatic promotion.

## Rollback

Turn the optional diagnostics off. Retain the private evidence already created.
No migration, ledger rewrite, scheduler change or replay of a paid import is needed.
The quota warning is advisory. Revert its code separately to remove it.
