# Phones: no Results link under the TT and handball offer

- Owner's request: at 900 px and below the "Výsledky →" link under the offer is hidden. Results stay reachable from the header icon and its Tenis / TT / Hádzaná tabs. Desktop keeps the link in the card row.
- Admin → Telegram skupiny: the existing title field is labelled "Názov sekcie na webe", because the owner did not recognise "Nadpis". Its storage and publishing are unchanged.

## Tests

- `browser_tt_page` and `browser_handball_page` check the link is visible only above 900 px.

## Risk

- CSS, two Admin labels and cache versions only. No data, access rule or model is touched.

## Rollback

- Revert this commit and deploy the web.
