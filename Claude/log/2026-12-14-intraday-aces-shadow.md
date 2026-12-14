Intraday PropLine N+ aces lines (owner 2026-12-14: lines for evening matches appear only in the afternoon). The existing research-only `propline_aces_shadow` capture now also runs in hourly `current-refresh` runs, when the `TBT_INTRADAY_APPEND` switch is on and `BLINQ_PROPLINE_ACES_SHADOW_ENABLED` is set for `current-refresh` dispatches. Later captures of the same betting day ADD only unseen lines (event, player, threshold, bookmaker). Earlier quotes, projections and shadow picks stay immutable, and each player keeps at most one shadow pick per day. Nothing goes into the official offer, KPI or CDB.

Requires a fresh PropLine archive before each hourly run: `propline-evening-odds.yml` with `allow_same_day=true`, run by an external cron.

Tests: new merge test and updated gate contract, 13 passed. Rollback: revert.
