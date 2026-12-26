# Admin: see the site as a level

- Owner's request: the level preview was hidden in Zobrazenie → Denná ponuka, could not be ended and did not follow the new header panel.
- A button „Zobraziť stránku ako …“ is now next to the level choice in Zobrazenie and in Horný panel, for all six contexts including EXPIRED.
- During the preview a bar at the bottom of every page switches the level and returns to Admin. Opening Admin ends the preview.
- The preview shows the level's default icons (not Admin's own), its access to table tennis, handball, Results and the comparator, and its number of today's picks. It includes unpublished changes and saves nothing.
- Switching to a level without access to the open sport returns to the home page. Today's settled count uses the same picks as the total.
- Only an admin account can start it. The server and what members receive are unchanged.

## Tests

- New `check_level_preview` in `tests/browser_tt_notify.py` (320, 390, 1440): header icons equal Admin's preview for four levels, own icons return, no preference write. Full pytest, `browser_admin_split`, `navigation_sync_contract` and `browser_preproduction_r61` pass locally.

## Risk

- The preview is a simulation on Admin's data. Results of every sport are scoped to the level and the member filter is hidden, and the account page still shows Admin's own name and e-mail.

- With a random selection every member gets an own pick, so the preview shows the right number of picks but not a particular member's pick; the offer and Results may name different ones.

## Rollback

- Revert this commit and deploy. No data or configuration changes.
