# BlinQ · Telegram group icon and Results chevrons

## Change
- The original Telegram group-card plane silhouette remains intact as a forced-colors fallback. A two-wing, folded-paper treatment and subtle glass lighting replace the flat icon in normal color mode. No link, tier, text, or panel layout changes.
- The Results category and native filter dropdowns use the same mint chevron; the category chevron reverses while open. Keep controls, native selection, filtering, calendar and pagination unchanged. Glyphs ignore pointer events. Style the focus and disabled glyphs and retain a system-color fallback.
- Existing CSS URLs are revisioned, with no additional request for either small SVG.

## Verification
Before/after desktop and mobile checks use a synthetic fixture; the draft does not claim production, member entitlement or Android verification.

## Risk and rollback
CSS-only control and icon rendering; no data or model changes. Revert this PR to restore both original CSS files and their versioned URLs.
