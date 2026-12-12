# Matchstat: per-player past-matches strategy (default collect)

- Probe run 48967704095: `/wta/player/past-matches/{id}` = 1 call → 82 matches, all with full serve stats (incl. ITF/Challenger). Local pairing of that one file vs CDB 2026: 69 paired, 52 staged, 382 new NULL-only values, 3 value conflicts quarantined (draws averaged ~230 values/call).
- Collector `--strategy players`: player pool from captured private raw (draws/past ids), ranked by count of finished CDB matches without service stats (name keys, aggregates only); each player refreshed at most every 14 days; same guarded client, run cap, provider header.
- Pair script reads `past-*.json` (stats at row.stats.player1/2; provider lists winner as player1 — rows violating that are skipped). Identity, winner, score, conservation and conflict guards unchanged.
- Workflow: `strategy` input (default players) downloads raw pool + checksum-verified CDB (0 API calls); build includes past files. Probe counter now sees past-matches stats.
- Tests: 17 pass. Rollback: run with strategy=draws or revert PR.
