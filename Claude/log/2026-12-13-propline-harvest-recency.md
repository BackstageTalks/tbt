# PropLine harvest: recency-first queue, skip sets-only players

**Finding (4 runs, 719 calls):** PropLine detailed stats (aces/DF/break points) exist for ~410 players and only since 2026-05; zero full 100-game pages. First ~540 calls exhausted the source; later queue = sets-only lower-tier players (`no_gain_40` stops were correct).
**Change:** registry stores `detail` per player; queue order = known detail players → unknown → sets-only, then newest match first, then gap weight. Daily runs now target fresh matches instead of the long tail.
**Tests:** `tests/test_propline_stats_harvest.py` (10 OK, incl. ordering).
**Rollback:** revert this PR.
