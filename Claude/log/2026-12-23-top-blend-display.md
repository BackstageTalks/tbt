# 2026-12-23: TOP shows the model + market percentage

**Why:** since 21 December the registered blend orders TOP, but the card still shows the raw model percentage.
Read-only replay of 61 days (16 October to 20 December, simplified current TOP rules, at most 5 a day, 225 settled
picks, blend not refitted): the card would say 69 %, the blend says 62 %, 60.4 % won (95 % interval 54 to 67 %).
The pre-registered window from 21 December (#2505) was not read.
**Change:** `marketProbability` in `web/app.js` returns `blend_probability` for cards marked `ranked_core` (TOP).
The confidence label and the order of cards follow the same number. Missing or invalid blend: model percentage as before.
**Unchanged:** which picks are chosen, LOCKS, VALUE, aces, model, odds, ledger, ROI.
**Known limit:** settled Results still show the model percentage stored at issue, so a TOP pick can read 62 % before
the match and 69 % in Results. Aligning them needs the blend stored at issue; old rows must not be rewritten.
**Evidence:** `tests/test_top_blend_display.cjs`, frontend checks. **Rollback:** revert.
