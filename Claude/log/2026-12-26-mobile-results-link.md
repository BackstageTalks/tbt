# Phones without the Results link, one notification card, clearer logo, access switch for the draw

- Owner's request: at 900 px and below the "Výsledky →" link under the TT and handball offer is hidden. Results stay reachable from the header icon and its Tenis / TT / Hádzaná tabs. Desktop keeps the link in the card row.
- Admin → Telegram skupiny: the existing title field is labelled "Názov sekcie na webe". Its storage and publishing are unchanged.
- Profile: the three or four notification cards are one card with a row and a switch per notice, tennis first. The same channels, handlers and stored preferences are used. Password reset and sign-out moved to the end of the window.
- Logo: the racket net has 8 instead of 18 strings each way, because the dense net merged into a grey patch in the header. The startup logo uses the same drawing.
- Tournament draw: Admin → Zobrazenie has a new "Pavúk turnaja" switch per level (`dashboard.bracket_page.plans`). Every member level stays open until Admin closes it; an expired account no longer opens the draw. `/v1/brackets` answers 403 without access and 503 when the settings cannot be read, so an outage never reopens a closed level; the header icon follows the shared padlock and upgrade rules, and Horný panel names where the access is set.
- Level preview: the draw shows predictions and odds only when the previewed level has them. Before, the preview showed the Admin's own data; real expired accounts never received predictions.
- Horný panel: on a wide screen the preview shows all icons at once; on a phone it scrolls to the icon just changed.

## Tests

- 72 server tests around the draw, access and panel pass on Python 3.11, including the new `test_bracket_page_access`; the padlock is checked in `browser_tt_notify`.

- `browser_match_reminders`, `browser_handball_page` and `test_offer_push_controls.cjs` pass locally; the Results link is checked above and below 900 px. The rest runs in CI.

## Risk

- Expired accounts lose the draw without predictions they could open before; this is the owner's request. No push channel, data or model is changed.

## Rollback

- Revert this commit and deploy. A published `bracket_page` setting is ignored by the previous version.
