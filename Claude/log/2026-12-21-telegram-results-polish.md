# BlinQ · Telegram group icon and Results chevrons

## Change
- The original Telegram group-card plane silhouette remains intact as a forced-colors fallback. A two-wing, folded-paper treatment and subtle glass lighting replace the flat icon in normal color mode. No link, tier, text, or panel layout changes.
- The Results category and native filter dropdowns use the same mint chevron; the category chevron reverses while open. Keep controls, native selection, filtering, calendar and pagination unchanged. Glyphs ignore pointer events. Style the focus and disabled glyphs and retain a system-color fallback.
- The collapsed mobile Filtre header now uses the same chevron. Keep its glyph at the trailing edge with space reserved for the selected scope; use the existing expanded state for its direction.
- Existing CSS URLs are revisioned, with no additional request for either small SVG.

## Verification
- Chromium on the component fixture at 390 and 1440 CSS pixels: no horizontal overflow; paper-plane background selected; forced-colors mode retained the original silhouette; category opened from the keyboard and flipped the chevron; native surface selection still worked.
- Mobile Filtre header in Chromium at 320, 390, 600 and 900 CSS px: both short and long scope labels kept the icon 14 px from the trailing edge, with ≥8 px text clearance and <0.02 px center offset. Enter expands and flips the glyph; no overflow. At 901 and 1440 CSS px the mobile header remains hidden. Before/after close-up at 390 CSS px is in evidence.
- Static checks: both SVGs parsed, CSS revisions changed, the application JS blob was untouched, and the Content Security Policy permits embedded image data.
- [Before and after evidence](../../docs/evidence/2026-12-21-telegram-results/) uses synthetic data. Production, member entitlement and physical Android were not tested.

## Risk and rollback
CSS-only control and icon rendering; no data or model changes. Revert this PR to restore both original CSS files and their versioned URLs.
