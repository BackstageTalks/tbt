# BlinQ boot loader v11

Use the compact 704 × 410 adaptation of v11 in the existing 352 × 205 frame. On very narrow devices the card now reserves space for both 12 px gutters. The ball settles above the i after 1.85 seconds. The final pose lasts up to 5.15 seconds before looping. App readiness dismisses the splash at any point, without a new timer.

Installed and browser launches select separately named app and web assets. Both currently use the same animation, 158,912 bytes instead of 269,276 bytes per request. A single shared 15,552-byte still takes precedence for reduced motion. Legacy GIF and WebP URLs redirect directly to the new web asset. No changes to authentication, session handling, models, data or workflows.

## Local verification

- The Python loader tests, repository audit and Node UI contract cover the new names, selection order, animation timing, cache revisions, sizing and redirects.
- Chrome 158 loaded a single expected image in each motion mode at 10 browser sizes. The normal local login fixture dismissed the splash in under a second at 390 × 844 and 1440 × 900. These are local timings only.
- Chrome app windows at both sizes reported standalone display mode, loaded the app file or static fallback and showed login when the held script resumed. No physical device test.
- [Browser screenshots](../../docs/evidence/loader-v11/) compare the 9891110 baseline with the compact loader. Startup was held for the captures.

## Risk and rollback

A fast start can finish before the first bounce. Revert this PR and redeploy to restore the previous media, dimensions and URLs together.
