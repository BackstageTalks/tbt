# Doubles: Challenger and WTA 125 back in the offer, prices reconnected

- **Why:** no doubles pick since 14 Nov 2026. Since e956eca7 (21 Nov) doubles read only ATP/WTA 250+; singles got Challenger, WTA 125 and ITF back later, doubles did not. #1917 also left doubles out of the PropLine winner loop, and the Slovak collector dropped every name with "/".
- **Change:** `doubles_scope` returns `offer` (250+, Challenger, WTA 125), `shadow` (native ITF) or nothing (mixed, legends, wheelchair, juniors, UTR, exhibitions; new team cups). ITF pairs enter the private doubles history and `research/tennis-jobs/doubles-itf/` in tbt-data only: never priced by paid calls, shown or settled as picks.
- **Prices:** API PRO first, then PropLine (respects `BLINQ_PROPLINE_WINNER_FALLBACK`), then the stored Slovak offer. Pairs are stored apart from singles. All four players must agree, start within 6 hours, one match only. Coloured dots work for doubles too.
- **Calls:** the categories are the ones singles already read (day cache). Added cost: one API PRO odds call per eligible Challenger / WTA 125 pair, plus PropLine event calls within its existing cap. Pulse: none.
- **Not changed:** DOUBLES-ELO-v1, 58 % floor, odds 1.35-3.50, limit 10, singles.
- **Tests:** new `tests/test_doubles_scope_and_prices.py`; scope tests that pinned the old rule updated.
- **Risk:** whether Tipsport, Nike and Fortuna list doubles through Pulse is unknown until the first collection; `doubles_funnel` in the refresh log shows it. The silence of 2-13 Nov is not explained by these causes.
- **After merge:** `data.yml` mode `doubles-data`, start 2026-11-21, end yesterday, to refill the lower-tier history. Not run yet.
- **Rollback:** revert this PR. History rows already stored may stay.
