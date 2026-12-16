# 2026-12-16 — Backtest of Tennis Abstract year-end Elo at season start

**Change:** manual workflow: archives up to 300 player profiles once (single `ASH` key, 1 free credit each, owner-approved) in private `research/apish/players/`, then measures whether 31 Dec surface Elo improves Jan–Mar predictions of the champion configuration.
**Method:** refit before Oct S-1, calibrate Oct–Dec S-1, score Jan–Mar S; the correction is fitted on earlier seasons only; day-cluster bootstrap; verdict rule fixed in code before the run.
**Limits:** blend/Elo weights of the champion were chosen on later data (same in both arms); TA may have recomputed past year-end values; no odds, so not yield.
**Risk:** no CDB, model or offer writes. **Tests:** tests/test_apish_elo_backtest.py. **Rollback:** revert PR.
