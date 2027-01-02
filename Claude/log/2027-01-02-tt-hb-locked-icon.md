# TT and handball without access keep a padlocked icon

- Owner's report: Silver has both icons on Zobraziť and access off; the icons disappeared instead of showing a padlock. The published configuration confirmed it: a padlock also needed Zamknúť, which means something else (the member cannot change the icon).
- Now Zobraziť alone decides for TT and handball: access on opens the page, access off shows the icon with a padlock and the upgrade offer, Zobraziť off hides it. Other icons keep the earlier rule.
- With the published settings Bronze and Silver get both padlocked icons. An icon the member hid stays hidden.
- Server access rules are unchanged.

## Tests

- `browser_tt_notify.py` covers the published Silver combination for both icons, the click, hiding and access on, at 320, 390 and 1440 px.

## Risk

- Presentation only.

## Rollback

- Revert this commit and deploy.
