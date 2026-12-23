# Table-tennis icon in the header

Replace the existing shorthand with the outlined table-tennis paddle from the owner reference. Both the desktop link and mobile shortcut use the same inline SVG, the existing `currentColor`, and the same viewBox. Routes, notification badges, labels, access, layout and other icons are unchanged. No new asset requests.

## Test evidence

`python tests/browser_tt_notify.py` passed before and after the icon change at 390 CSS px (mobile) and 1440 CSS px (desktop) in Chromium with the existing synthetic account and notification mocks. Visibility, badge, click route, keyboard menu dismissal and panel hiding were verified. No physical device or production run performed.

- [Mobile before / after, 390 CSS px](../../docs/evidence/2026-12-22-tt-header-paddle/mobil.webp)
- [Desktop before / after, 1440 CSS px](../../docs/evidence/2026-12-22-tt-header-paddle/desktop.webp)

## Risk and rollback

At the smallest rendered size the face divider is finer than the outline. The existing strokes, hit target and badge remain in use. Revert the PR's merge commit to restore both original SVGs; no data or settings need rollback.
