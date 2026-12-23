# 2026-12-23: follow the market in TOP

**Display:** since 21 December the registered model + market blend orders TOP, but the card shows the raw model
percentage. `marketProbability` in `web/app.js` now returns `blend_probability` for published TOP cards. The confidence
label and card order follow it. Missing or invalid blend: model percentage as before.
**Private measurement:** new offer-shadow variants. `top_market`: market favourite from 55 % and odds from 1.50, model
agrees, at most five a day by market probability. `top_market_refused`: the same favourites the model is against.
**Why:** read-only replay with ITF removed by tournament name, picks through 20 December. 10 November onward, 37 days:
current rule 62.3 % of 106, `top_market` 64.3 % of 129 (difference -5 to +9 points). Favourites from 55 % with the
model against won 54 % of 83 before 10 November and 45 % of 47 after, the market expected 58 %. Not proven, so it is
measured first. A learned filter with rest, workload, form, surface, ranking and H2H did not beat the market.
**Unchanged:** live picks, LOCKS, VALUE, aces, model, odds, ledger, ROI, provider calls.
**Known limit:** settled Results still show the model percentage stored at issue.
**Review:** after about 150 settled `top_market` picks. **Tests:** `test_top_blend_display.cjs`,
`test_offer_shadow_market.py`, full suite. **Rollback:** revert, no data to clean.
