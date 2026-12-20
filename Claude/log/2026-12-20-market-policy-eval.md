# 2026-12-20: pre-registered market policy comparison (#2505)

**Change:** `scripts/market_policy_eval.py` compares A champion, B margin-free market, C market + movement, D model + market + movement and E the 4 December blend on the private candidate archive that every prediction run already stores. It is the B/C/D shadow: nothing runs in production and `market_rank_shadow.py` is untouched. Weights, window (from 21 December) and minimums (1,500 candidates, 300 with a 2 pp move, 28 days) are frozen in the config.
**Guards:** metrics stay hidden until every minimum is met, then the sample closes on that day. Movement counts only once its archive file or checkpoint was readable. Day bootstrap, Holm for C and D against B. Missing movement falls back to B.
**Limits:** TOP and VALUE figures are simplified lists, not the full selector. C and D weights come from only 422 matches of one week. The raw champion value is read from `market_blend` if #2507 is ever ON.
**Tests:** `tests/test_market_policy_eval.py`. **Rollback:** revert; no data or production effect.
