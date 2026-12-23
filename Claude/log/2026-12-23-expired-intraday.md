# 2026-12-23: an expired intraday pick no longer blocks the web deploy (#2417)

**Why:** a pick added during the day was valid when prepared, but the deploy came after its start cutoff. The freeze guard then refused the whole release (run 49778979446).
**Change:** before the guard, `prepare_feed.py` leaves out intraday picks that were never issued and are within 10 minutes of, or past, their cutoff. The evidence and confirmation steps accept exactly the rows the prepared feed left out.
**Unchanged:** the guard itself, issued picks, prices, access, Telegram, private feed and ledger. A pick of another origin or without a valid start time still stops the deploy.
**Limit:** a pick can still expire if preparing and deploying takes longer than 10 minutes; the deploy then stops as before and the next one leaves it out.
**Tests:** `tests/test_expired_intraday_rows.py`; before the change the same input is refused.
**Rollback:** revert this PR.
