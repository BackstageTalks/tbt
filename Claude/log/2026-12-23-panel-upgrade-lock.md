# 2026-12-23: quick panel – same list in desktop Admin, Upgrade fixed for Bronze

- **Why:** settings opened from desktop Admin listed 4 icons instead of 9, because Admin shares the phone menu class. The owner also wants Upgrade to be hideable only from Silver up.
- **Change:** the five phone-only omissions now depend on the width (up to 900 px). Bronze, trial and expired accounts have no Upgrade checkbox and an earlier stored choice is ignored; it is re-evaluated with each loaded account.
- **Unchanged:** access rules, prices, the logo menu, other icons and per-device storage.
- **Evidence:** `tests/browser_tt_notify.py` at 390 and 1440 px covers Admin and five plan/status pairs. Not verified on a real device.
- **Risk:** low, display only. **Rollback:** revert the PR.
