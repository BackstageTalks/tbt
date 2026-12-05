# C-039.D: separate market-favourite table in the daily blend monitor (#2093)

- Existing `odds_band_calibration` (issued selection, fair odds) is unchanged.
- New `market_favorite_calibration`: one decided canonical match per row, original two-way price **with margin** from the verified issued snapshot, outcome of the market favourite, bands 1.0–2.0 by 0.10 (+ ≥2.0 and 1.0–1.2), n, wins, Wilson 95 %, `INSUFFICIENT_SAMPLE` under n=50.
- Excluded and counted: equal prices, contradicting issued selections of the same match, unverified/undecided rows (admission, timing and settlement gates are reused from the shadow `collect`).
- `new_matches_after_adoption`: separate bands only for matches first issued after the fixed-config adoption day, apart from the rolling window.
- `collect` keeps the pair and selected index internally only when `settlement_since` is set (daily monitor); the private shadow report output is unchanged. No provider calls, selection, KPI or model change.

## Test evidence
- `tests/test_blinq_daily_blend.py` + `tests/test_blinq_blend_shadow.py`: 27 passed locally (synthetic 1.75/2.10 → band [1.7,1.8), opposite selections → 1 row, equal prices, conflict, new-match split, no identifiers in output).
- Full suite: relies on CI (local env lacks some deps).
- Production output unverified until the next scheduled monitor run.

## Rollback
- Revert this PR; the field is additive and read by nothing else.
