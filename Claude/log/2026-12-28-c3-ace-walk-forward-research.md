# C3 · Offline chronological ace-count research

This isolated manual evaluator extends the unfinished Codex C3 replay. It is
not imported by the production pipeline and does nothing unless invoked
with `--offline-ace-study`. It reads only verified 2018–2025 history, checks the
inventory and bundle SHA256 and each annual asset digest, retains only used
count fields, and withholds conflicting identities. It never writes history,
a model, issued picks, a ledger or provider data. No workflow is necessary.

Protocol fixed before scoring:
- 2018–2023 history warm-up; 2024 development; 2025 single confirmation.
  No 2026 history is opened. All forecasts for a UTC date are made before
  observing any of that day's results.
- Reproduce the production count projection on the same bounded history and
  its exact provisional discretized-normal half-line probability. The Most
  Aces calibration uses prior-day-only historical examples, so this is not a
  claim of exact parity with historical published confidence/selection.
- Compare fixed ace rate × expected service points, surface context, a
  prior-day Elo-derived match length proxy (no fabricated market odds),
  recent rates, prior-season exact tournament IDs, and a fixed
  negative-binomial distribution with extra count variance.
- Score both players on identical completed held-out fixtures, report
  coverage/fallbacks, calibration, log loss, Brier, count MAE/bias, and
  paired UTC-day bootstrap intervals. Most Aces ties are not losses.
  Top-five research rankings are not issued bets. In the absence of archived
  real offered lines, half-line probabilities are diagnostics, not ROI.
- Choose at most one candidate using only 2024; 2025 can reject it but
  cannot change the choice. A candidate is not a production replacement.

Local reproduction (from repository root, pinned training dependencies):
```sh
PYTHONPATH=api:research python -m unittest -v research/test_ace_walk.py
PYTHONPATH=api:research python research/ace_walk.py --offline-ace-study --history /path/to/verified/snapshot
```

Local test evidence: 9 synthetic tests passed (production count, O/U and PAV
parity, date bounds/default-off, identity quarantine, no same-day leakage,
selection, ties and metrics). An actual 2018 bounded-reader sample of 421
rows matched the canonical reader's relevant fields exactly. All eight
annual file SHA256 values match both supplied manifests; history inventory
SHA256 6ccbc3b7ad4463e2a539f43a8698b62a5bc5b4479ca5dee99e9718d19eca8917.
Source base 7e5d6be96d56f912ddebb2924c6b056df1cdf14a. Full replay is executing;
do not infer improvement while the aggregate results are pending.

Risk: historical aliases, incomplete service denominators and missing odds
limit coverage; market-price accuracy and published ROI are not measured.
Candidate research is off by default; rollback is simply to omit this
standalone research invocation. No production changes.
