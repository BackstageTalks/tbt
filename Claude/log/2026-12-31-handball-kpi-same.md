# Handball KPI cards: the same indicators as table tennis

- **Why:** owner's request; handball had its own list with "Vyhodnotené TOP" and TOP in every name.
- **Change:** handball uses the table tennis list and the same default cards: today, success rate, average odds, ROI. "Vyhodnotené" is no longer offered. A card saved with it shows an indicator that the other cards do not. The help text in Admin now matches the calculation.
- **Unchanged:** how values are counted (TOP tips; allowed categories when YIELD from verified odds is on), other saved cards, periods, the fourth card, tennis and table tennis. The API still accepts the old saved value.
- **Test evidence:** `tests/browser_handball_page.py`, `tests/test_admin_split.py`, `tests/test_handball_board.py`, `tests/test_sport_verified_yield.cjs`.
- **Risk:** low, card selection and labels only.
- **Rollback:** revert the PR.
