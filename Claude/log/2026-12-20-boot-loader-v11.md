# BlinQ boot loader v11

The browser places the supplied transparent iQ still directly on the existing page background. It retains the loading caption without a border. Standalone app windows retain the compact framed animation, with a matching still when motion is reduced. Each mode requests only its selected file.

All three assets use the existing 704 × 410 canvas in a 352 × 205 px frame. Narrow screens reserve both 12 px gutters. The web still is 22,158 bytes and matches the supplied PNG pixel for pixel. The app animation is 158,912 bytes. The old animation was 269,276 bytes. The ball settles after 1.85 seconds and holds for 5.15 seconds before looping. Startup can dismiss the loader immediately. Legacy GIF and WebP URLs redirect directly to the new web file.

## Local verification

- 63 Python tests passed across modules referencing the loader. The repository audit and Node UI check passed.
- Chrome 158 loaded the borderless web still across 10 browser viewport sizes in both motion modes. Local login startup dismissed the splash in under a second at 390 × 844 and 1440 × 900. These are local timings only.
- Standalone Chrome windows at both sizes selected the animation or reduced-motion still as expected. Login opened when the script resumed. The Android install browser test passed with a process-local WebP MIME registration on Windows. No physical device test.
- [Browser and standalone screenshots](../../docs/evidence/loader-v11/) compare the 9891110 baseline with the new loader. Startup was held for the captures.

## Risk and rollback

A fast start can finish before the first bounce. Revert this PR and redeploy to restore the previous media and URLs together.
