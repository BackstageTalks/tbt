# PropLine whole-tennis odds snapshots (own CLV + line movement)

**Change:** `scripts/propline_odds_snapshot.py` + `propline-odds-snapshots.yml`. Hourly run (external cron at :00) takes 12 snapshots of `GET /sports/tennis/odds` (5-min ticks) on supplemental keys B/M/K/D, reserve 50/key; one hourly file per UTC hour in tbt-data `research/propline-odds-snapshots/` with base state + change-only quotes. ~288 requests/day. Basis for own closing lines (CLV) and intraday movement without paid Hobby endpoints. Read-only.
**Tests:** `tests/test_propline_odds_snapshot.py`.
**Rollback:** repo variable `PROPL_SNAPSHOTS_DISABLED=true` or revert.
