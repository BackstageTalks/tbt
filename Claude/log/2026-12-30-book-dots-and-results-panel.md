# Bookmaker dots stacked in every sport, handball included; no second wallpaper on member pages

- **Change:** (1) a handball row may carry the bookmaker of its issued price and shows its dot (Niké orange, Tipsport blue, Fortuna yellow); (2) the dots stand above each other on every width in tennis, table tennis and handball; (3) the large card of the member pages (Results and the others) no longer paints its own scaled copy of the wallpaper. Requested by the owner on 30 December 2026.
- **Unchanged:** prices, picks, results, KPI, access and Admin. A row without a bookmaker looks as before.
- **Order:** this goes first; HBT2 starts to send the name after it is live.
- **Test evidence:** board tests, the handball browser test at seven widths, the full suite, and screenshots before and after on phone and desktop.
- **Risk:** low, one optional field with a fixed list of names and three style rules.
- **Rollback:** revert the HBT2 change first, then this PR.
