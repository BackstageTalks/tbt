# 2026-12-28: the first price wave keeps the median BlinQ already issues

**Why:** B1 (#2757) accepted one named bookmaker only. In December 573 of 1,193 priced morning rows (48 %) carry a verified median of several named books, so they lost their price. That, together with October and November snapshots which never stored a bookmaker name, made the B2 (#2762) replay look far worse than it is.
**Change:** a stored classical median with at least two distinct named books, a matching count and matching prices is accepted whole as the first price. It is preferred to the best single price, which would flatter the selected side. Contradictory or incomplete medians are still refused. Everything stays behind `TBT_BLEND_TWO_WAVE`, off by default. VALUE is untouched.
**Tests:** 48 in `test_winner_waves.py` (9 new), 2,960 further tests that touch prices, selection or publication.
**Replay (retrospective, B1 + B2 + this change, 67 mornings, 16 October to 27 December, without Pulse pages):**

| TOP | today | as in #2762 | with this change |
|---|---|---|---|
| Strict, December (24 days) | 64 picks, 7 empty days, 60.3 % | 49, 9, 62.8 % | 81, 7, 64.5 % |
| Diagnostic with unnamed October and November books (67 days) | 139 picks, 31 empty days, 56.7 % | 144, 33, 63.4 % | 176, 31, 64.0 % |

December alone is not proven (hit rate difference 95 % CI -3.3 to +10.6 points). The 67-day difference is +1.2 to +12.8 points, but it was seen after the change was designed and is not a blind test. The formal B2 gate still says NOT_PASSED, because log loss is compared on different picks (.6769 against .6741).
**Risk:** low while off. Runtime and the real page are not measured. No activation is requested.
**Rollback:** leave the switch off or revert.
