# Tournament logos fill their tile; a tidy PROJEKCIA row

- **Why:** owner's request with phone screenshots.
- **Change:** tournament and league logos use the whole tile instead of a small picture in its corner, in the offer and on Results. On phones the PROJEKCIA row of aces, double faults, games and sets starts at the card's left edge, in the style of the label above the pick. Games and sets no longer repeat "predikcia gemov / setov"; the desktop caption is "projekcia".
- **Unchanged:** values, order, names and flags of TT leagues, card names, detail windows.
- **Test evidence:** before/after renders at 390 and 1280 px; `tests/browser_tennis_projection_labels_20261228.py`, `tests/browser_sport_verified_yield.py`, `tests/browser_handball_page.py`, `tests/browser_tt_league_logos.py`, `tests/browser_mobile_projection_cards.py`. `tests/browser_mobile_header.py` now expects the 8px gap; it still stops later at the 320px KPI fit check, and `tests/browser_tt_page.py` at the empty morning offer text. The header KPI failure is reproduced on main; the TT one was seen on main earlier.
- **Risk:** low, presentation only.
- **Rollback:** revert the PR.
