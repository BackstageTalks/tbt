# The offer covers the whole betting day, 06:00 to 06:00

**Owner rule (2 January 2027, repeated):** the betting day is 06:00 to 06:00 the next day. Results, ledger and odds requests already used it. Selection and the public board stopped at midnight.

- `_belongs_to_public_offer_day` and `visible_feed` now use the same day [06:00, next 06:00) Bratislava.
- Matches from 00:00 to 05:59 belonged to no offer: too late for today, already started at 06:00 tomorrow. In the Australian season that is most of the main tour.
- `winner_input_audit`: night matches count as eligible; `before_open` stays for the hours before the day opens.

**Measured on the feed of 2 January (04:30 UTC):** 55 of 74 rows were rejected as another date; no TOP pick was visible on the web.
**Unchanged:** model, probabilities, floors, odds limits, daily limits, results, ledger.
**Risk:** more candidates compete for the same daily limits. **Rollback:** revert the PR.
