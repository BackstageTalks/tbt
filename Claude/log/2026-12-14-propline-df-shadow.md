PropLine double faults (owner 2026-12-14): the free PropLine capture now also requests `player_double_faults`. N+ milestones are parsed per single bookmaker into a separate `double_faults_markets` list, so the aces contracts and CDB staging stay unchanged. The research-only `propline_aces_shadow` attaches the model DF count projection (`ace_selection._projection`, market `double_faults`) with probability and EV. Picks are made one per player and market. Settlement uses `p{slot}_double_faults` with market-scoped keys and backward-compatible aces keys. Hourly merges are market-scoped. Archives captured with the old URL are still accepted. No offer, KPI or CDB changes.

Tests: PropLine, evening and pairing suites, plus new DF parser and legacy URL tests, 208 passed. Rollback: revert.

Review fixes (Codex #2354): DF-only events are included in `observed_prematch_priced_events`. The workflow archive validator now uses `accepted_source_urls`, which accepts both the new and the legacy query.
