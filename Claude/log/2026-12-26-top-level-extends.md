# Highest level: Extend instead of Upgrade

- Owner's request: Diamond has nothing to upgrade to but can extend. The crown icon was hidden for that level; it is now shown as "Predĺžiť" and opens a window with the member's own level, the remaining time and the payment link.
- Not shown for a lifetime account or when Admin has no payment link for the level. The locked-section window is unchanged.
- The mobile menu takes its label from the same button. Admin → Horný panel describes the new state.

## Tests

- `browser_access_odds`: lifetime, missing link, timed account, single card with the link, at 1440 and 390 px.

## Risk

- Display only.

## Rollback

- Revert this commit and deploy.
