# TT and handball results

Start on Všetky kategórie. Sections keep their own period, membership and league filters. Combine eligible rows after each category's membership rank limit. An identical TT winner (same league, start, ordered players and predicted side) counts once, with TOP preferred over LOCKS. Distinct handball markets and goal lines remain separate. Only TOP contributes to TT price, ROI and profit.

Offline Chromium, deterministic renderer fixture at 360, 390 and 1280 px. Baseline 3c46487 defaults to daily and shows one row per sport, failing the regression test. The candidate shows two TT and three handball results. Individual categories, membership cut, TT ROI, league and empty single-category state tested in tests/browser_sport_categories.py. Screenshots under docs/review/sport-categories. No physical device or production run.

Risk includes a duplicate across different rescheduled times, since no stable match ID is required in this payload. Revert this PR to restore separate defaults.
