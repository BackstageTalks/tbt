# PropLine stats harvest on B/M/K/D keys

**Change:** new `scripts/propline_stats_harvest.py` + `propline-stats-harvest.yml` (workflow_dispatch, external cron). Collects PropLine `players/{name}/games` logs (aces, double faults, converted break points) for 2026 ATP/WTA CDB gaps on supplemental keys PROPL_B/M/K/D (never PROPL). Registry in tbt-data `research/propline-stats-harvest/registry.json.gz` prevents re-downloading pages. CDB write = existing `propline_nightly_cdb.py publish` (NULL-only, global writer lock, persisted read-back).
**Tests:** `tests/test_propline_stats_harvest.py` (keys, production key exclusion, duplicates, reset window, 429, reserve, errors, run cap).
**Risk:** provider schema change → harvest stops early with 0 cells; CDB guarded by existing writer checks.
**Rollback:** set repo variable `PROPL_HARVEST_DISABLED=true` or revert this PR.
