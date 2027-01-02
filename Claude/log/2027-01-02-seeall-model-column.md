# Whole offer: projection no longer collides with the percentage

- **Why:** owner's desktop screenshot; in the MODEL column "PROJEKCIA" ran into the percentage for games and aces.
- **Change:** the percentage with its bar comes first, as in the other rows, and the projection is a small line under it. Desktop (901 px and wider) only.
- **Unchanged:** values, order, phone and tablet cards, other tabs.
- **Test evidence:** before/after renders at 390, 820, 1024 and 1345 px; `tests/browser_seeall_model_column.py`.
- **Risk:** low, presentation only.
- **Rollback:** revert the PR.

## Upgrade hint closes with its page

- **Why:** owner's screenshot; the tennis "Upgrade na PLATINUM" hint stayed open over the TT offer.
- **Change:** the hint closes on every page or sport change, when its button disappears, and two seconds after the mouse leaves it.
- **Test evidence:** `tests/browser_access_hint_closes.py` fails on main and passes here.
- The hint also has a small × in its corner (owner's request), on phone and desktop.
