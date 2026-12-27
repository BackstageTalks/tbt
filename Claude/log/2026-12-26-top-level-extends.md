# Extend for the own level, profile window in four sections

- Owner's request: Diamond has nothing to upgrade to but can extend. The crown icon was hidden for that level; it is now shown as "Predĺžiť" and opens a window with the member's own level, the remaining time and the payment link.
- Not shown for a lifetime account or when Admin has no payment link for the level. The locked-section window is unchanged.
- The mobile menu takes its label from the same button. Admin → Horný panel describes the new state.

## Extend button and Admin preview

- The own level's extension in the Upgrade window has its own look with the remaining time. The Admin preview of a paid level now shows "Predĺžiť" too (it said AKTUÁLNY, because the Admin account has no end date). Free Bronze has no end and nothing to extend.
- The label of the own level is shorter ("Tvoja úroveň") and sits in the corner, so the cards line up.
- All buttons in the Upgrade and Profile windows share one calm style: flat, white text, thin border (owner: no mix of white and black text, less pushy).
- The top level is not offered when Admin turned the plan off (Codex finding).

## Profile window

- Owner's finding: too long, and password and sign-out badly placed. The window has a short summary (level, remaining time) and four sections: Profil, Členstvo, Upozornenia, Ikony. Password and sign-out are described rows under "Zabezpečenie účtu".
- Same controls, ids and handlers as before; the separate account page is unchanged.

## Tests

- `browser_account_membership`: profile without scrolling from 390 px, no side overflow from 320 px, switching by keyboard, open section kept after a repaint. `browser_match_reminders` and `browser_tt_notify` open the right section first.

- `browser_access_odds`: lifetime, missing link, timed account, single card with the link, at 1440 and 390 px.

## Risk

- Display only.

## Rollback

- Revert this commit and deploy.
