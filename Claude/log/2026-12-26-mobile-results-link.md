# Phones without the Results link, one notification card, clearer logo strings

- Owner's request: at 900 px and below the "Výsledky →" link under the TT and handball offer is hidden. Results stay reachable from the header icon and its Tenis / TT / Hádzaná tabs. Desktop keeps the link in the card row.
- Admin → Telegram skupiny: the existing title field is labelled "Názov sekcie na webe". Its storage and publishing are unchanged.
- Profile: the three or four notification cards are one card with a row and a switch per notice, tennis first. The same channels, handlers and stored preferences are used. Password reset and sign-out moved to the end of the window.
- Logo: the racket net has 8 instead of 18 strings each way, because the dense net merged into a grey patch in the header. The startup logo uses the same drawing.

## Tests

- `browser_match_reminders`, `browser_handball_page` and `test_offer_push_controls.cjs` pass locally; the Results link is checked above and below 900 px. The rest runs in CI.

## Risk

- Web layout, texts and cache versions only. No push channel, access rule, data or model is changed.

## Rollback

- Revert this commit and deploy the web.
