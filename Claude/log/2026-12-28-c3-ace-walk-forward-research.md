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
Source base 7e5d6be96d56f912ddebb2924c6b056df1cdf14a. The full replay completed successfully on the pinned draft's exact research
algorithm (exit 0). Production formula parity also held for 1,664 actual
bounded-history projected players, with maximum numerical deviation
2.49e-14.

## Measured result — NO_GO_CONFIRMATION

Verified all 512,294 source rows from eight 2018–2025 partitions.
Withheld four ambiguous identity copies. 132,922 paired matches were scored:
62,793 development (2024), 70,129 independent confirmation (2025).
Native historical service-point evidence supported 229,666/265,844 player
forecasts, with baseline fallback for the rest. The predeclared development
rule selected only the fixed overdispersed candidate.

| Metric | Baseline 2025 | Selected candidate 2025 | Paired candidate−baseline 95% UTC-day CI |
| --- | ---: | ---: | --- |
| All-player count MAE | 1.715974 | 1.717041 | −0.005152 to +0.007423 |
| Player O/U log loss | 0.267021 | 0.237841 | −0.031169 to −0.027230 |
| Player O/U Brier | 0.070427 | 0.069295 | — |
| Most Aces log loss (ties excluded) | 0.588668 | 0.590602 | +0.000516 to +0.003390 |
| Most Aces research top-five hit (no ties) | 94.32% | 93.27% | — |

The joint confirmation gate fails: keep the current projection. The O/U
distribution improvement is substantial, but Most Aces worsens and count
MAE does not improve. All other confirmation candidates are diagnostic only;
do not select a different one from the holdout.

Exploratory confirmation subgroup signals: ATP (4,496 matches) improves
MAE by 0.14865, O/U loss by 0.06914 and Most loss by 0.01329; WTA (3,800)
improves by 0.02806, 0.05496 and 0.00695 respectively. All their paired day
intervals exclude zero, while ITF/UTR Most Aces worsens. These are subgroup
diagnostics, not a basis for promotion; pre-register an independent
ATP/WTA or O/U-only prospective shadow before any further decision.
At 3.5 the O/U candidate worsens; higher lines 7.5–12.5 improve.

Complete aggregate output SHA256
5983807b2a5e500f9553c892276a837424e5bb3138033baaf0940c3cb660c02f
(1,507,252 bytes, independent byte-identical readback). The report contains
tour, surface, gender, line-grid calibration and intervals, with no raw rows.

Risk: historical aliases, incomplete service denominators and missing odds
limit coverage; market-price accuracy and published ROI are not measured.
Candidate research is off by default; rollback is simply to omit this
standalone research invocation. No production changes.
