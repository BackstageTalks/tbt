# PropLine closeout – Codex review fixes on #2244

- Isolated bulk-odds failure (5xx, network, throttle, bad shape) is recorded as `odds_error` and no longer blocks the gap-stats phase and CDB publish.
- After odds are collected, the per-run 50-call odds reservation is released (`odds_floor`/`run_odds_reserve` → 0); evening reserve (15) still enforced in `request()`.
- Leftover budget fetches per-event detail (primary player-prop surface) for the nearest ≤100 future events whose bulk row had no aces/DF/niche props.
- Tests: 45 nightly tests pass (new: bulk 502 still runs stats with released reserve). Rollback: revert PR.
