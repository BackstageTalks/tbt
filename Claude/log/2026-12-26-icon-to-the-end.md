# Send a header icon straight to the end

- Owner's request: beside ↑ and ↓ a third button (arrow onto a bar) moves an icon to the end of the order. It is in the member's "Ikony v hornom paneli" and in Admin → Horný panel, in the existing button style. Icons locked by Admin keep their place.
- On phones the arrows of the member's list are 40 px wide (36 px below 380 px) and 44 px high, so the names fit on one line.
- Defaults are unchanged: a member without own changes, and "Obnoviť predvolené nastavenia", use the order Admin set for the level.

## Tests

- `browser_tt_notify` covers the new button in both lists, its disabled state on the last icon and the name width at 360 and 390 px.

## Risk

- Display and order only; storage, sync and access are unchanged.

## Rollback

- Revert this commit and deploy.
