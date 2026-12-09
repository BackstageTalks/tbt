# SETS shadow keeps running while the market is suspended

`TBT_SETS_SUSPENDED` / `TBT_GAMES_SUSPENDED` used to empty the candidate list before selection, so the point shadow got no offer row, no priced receipt and no confidence floor for that market and could not collect comparable results. Now a suspended market keeps its exact selection and floor; its cards are flagged `shadow_only`, excluded from the published cards, priced together with them (same event cap, prefetched odds, no extra provider requests in odds-first mode), split off after pricing and handed only to the point shadow context.

Test: `tests/test_sg_selection.py` (suspended SETS: not published, shadow-only list with floor), point shadow / pipeline tests pass. Risk: shadow-only events can take slots in the non-prefetch odds event cap after the published events. Rollback: revert this PR.
