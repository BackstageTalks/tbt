# Matchstat: probe mode + multi-season build (#2243)

- `mode=probe`: exactly 1 whitelisted read-only call (`/{atp|wta}/player/past-matches/{id}` with include=…stat, GameYear filter; or `/extend/api/historical-odds/history?match_key=…&market_id=1`) through the guarded adapter. Raw payload only in a private immutable `blinq-matchstat-probe-<run>` release; public summary = counts + key shape. Collector state untouched.
- `mode=build` now pairs every captured season present in the raw draws (e.g. 2026 + 2025 fallback), merging into one multi-year NULL-only batch (`year_digests` already multi-year in `cdb_matchstat_batch.py`).
- Tests: 25 pass (new probe whitelist test). Rollback: revert PR.
