# #2505 Match Winner pre-request coverage

Morning run 50720237962, job 156510547411, requested all 6 eligible primary prices. Two were available, four had no winner market and PropLine attached two fallback quotes. The later 68-row selection snapshot covers a different population.

Add aggregate counts to the primary odds report. Indexed rows split into unscheduled/outside window, already started, ineligible and eligible. Ineligible events count only the first failed standard condition after both paths rejected them. The event cap applies after eligibility. No changes to selection, request order, API budgets or training.

Offline on 3932f7cf plus this diff, 115 tests passed in test_market_selection.py, test_morning_prices.py and test_primary_winner_reject_reasons.py. No live provider calls. Verify the partition in the next natural refresh after merge. Risk is diagnostic drift if the standard gate changes. Roll back by reverting this commit.
