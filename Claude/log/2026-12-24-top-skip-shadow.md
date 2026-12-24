# 2026-12-24: Silent measurement of risky TOP picks

**Change:** the private offer shadow splits the live TOP picks of the day by two skip rules and settles both halves: `top_history_skip` / `top_history_keep` and `top_drop_skip` / `top_drop_keep`. They show in Admin with the other shadow variants. The public offer, order, odds, notices and the model do not change.
**History rule:** break and number of matches against the opponent, and Elo and surface Elo against the market. Weights fitted on 2023-25, limit = top fifth of January-June 2026.
**Evidence (favourites with opening odds 1.50-1.90, CDB):**

| Period | Skipped | Hit | Kept hit | Against the price |
|---|---:|---:|---:|---:|
| 7/2023-2025 (fit) | 11,168 | 54.1 % | 57.6 % | -4.6 +- 1.0 |
| 1-6/2026 (limit) | 2,364 | 55.3 % | 58.2 % | -3.8 +- 2.2 |
| 7-12/2026 (unseen) | 1,979 | 53.7 % | 57.0 % | -4.2 +- 2.4 |

Own settled TOP since 15 September 2026: skipped 57 picks 54.4 %, kept 270 picks 58.5 %. Too few to prove anything alone. Kept picks still lost money there (ROI -6.9 %), so the rule reduces losses, it does not make a profit.
**Odds fall:** the earlier finding (47.6 % against 57.6 %) compared with the opening price. Against the price at the time of the pick the fall adds nothing (-1.2 +- 2.4, -1.8 +- 5.6, -1.2 +- 7.9 for a fall over 5 points). It is measured only to confirm that; do not switch it on.
**Decision:** after 150 settled TOP picks. Switch the history rule on only if the skipped half is again clearly worse than its price.
**Limits:** the first capture of the day is frozen, so picks added later that day are not in it. A pick with unknown history, or a market underdog, is in neither half.
**Tests:** `tests/test_offer_shadow_skip.py` and the existing offer shadow tests.
**Risk:** low, capture errors are already caught and cannot stop the offer. **Rollback:** revert.
