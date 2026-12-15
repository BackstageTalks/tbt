Odds snapshot coverage (owner 2026-12-15, "oprav"). The 17:00 run had a complete RapidAPI H2H pair for 139 of 219 scheduled matches. 16 matches were tried with detail calls and none had odds; 64 were never tried because of the 40-call limit. RapidAPI alone cannot reach 80 %. Four of the last six runs failed: a RapidAPI ProviderError skipped PropLine and turned the run red.

Changes in `scripts/odds_snapshot.py`:
- PropLine H2H is captured as a secondary source (`SECONDARY_MARKETS`). Its rows stay `provider="propline"` and never overwrite or relabel RapidAPI rows. The offer already has the PropLine winner fallback (`BLINQ_PROPLINE_WINNER_FALLBACK`).
- A RapidAPI error no longer skips PropLine. The reason is kept in `propline.diagnostics.primary_error`.
- A partial capture gives a warning instead of failing the run. The run fails only when nothing was captured.

Tests: odds snapshot, timed odds, closing receipts, CLV and movement, 69 passed. Rollback: revert.
