# PropLine: seven accounts used together

- **Why:** on 15 Dec the primary account PROPL was nearly empty in the evening while B/M/K/D had about 3,275 unused calls. The bracket price job failed every ten minutes on the PROPL reserve.
- **Change:** added accounts L and BT everywhere the supplemental set is used. Predictions start on PROPL and continue on the other accounts when it reaches its reserve. Bracket prices and the hourly odds snapshot use the supplemental accounts first and PROPL only as a last resort. Only a reached reserve or HTTP 401/403/429 moves to the next account; outages do not. Existing total call caps are kept. Blank and duplicate keys are skipped. Admin API page shows L and BT.
- **Event details removed from the odds snapshot:** in 8 compared captures (13-15 Dec) details added 0 quotes to the one board call, so the snapshot uses 1 call instead of up to 16.
- **Unchanged:** offer selection, model, odds priority (RapidAPI first), CDB writes, evening archive and nightly closeout (still PROPL).
- **Risk:** failover in the prediction job is tested offline only; it acts only when PROPL is exhausted. L and BT are unverified until the first live run.
- **Rollback:** revert PR.
