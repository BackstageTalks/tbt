# TT offer in time order

- **Why:** owner's request; EXTRA and DAILY were ordered by strength.
- **Change:** both TT offer cards list the earliest start first. The order is applied after the membership limit, so every level sees the same picks as before.
- **Unchanged:** selection, limits, odds, results, other sports.
- **Test evidence:** `tests/test_tt_offer_time_order.cjs`.
- **Risk:** low, presentation only.
- **Rollback:** revert the PR.
