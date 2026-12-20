# Slovak odds: outlined SK badge

- Replace the solid blue SK with a transparent rounded outline and light-blue text. Keep the bookmaker tooltip, accessible name, provider rules, odds and legacy Fortuna mark unchanged.
- Test: node syntax and browser access/odds regression passed at 390 and 1440 px; the GAMES and All price paths were exercised with synthetic quotes. Additional Chromium geometry with a 1.60 GAMES quote confirmed inline alignment in member layout at 320, 390 and 1440 px and Admin at 1440 px. The baseline narrow Admin table already wraps this cell; its layout is not changed by this patch.
- Risk is visual only. If needed, revert this PR; no provider, API or data changes.
