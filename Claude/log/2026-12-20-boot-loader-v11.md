# BlinQ boot loader v11

The web app and installed PWA share the same boot screen. Use the approved 479 × 1000 animated WebP unchanged (280,172 bytes, SHA-256 `0fc67bbd3ced1c872b0d52de6b8eb606f6870fb7f94a8a0af368897b7472cbc0`). The reduced-motion picture uses a 23,512-byte static export of the last frame. Both paths and the stylesheet have a loader-specific cache revision. The frame scales to leave room for the loading caption. Boot still ends as soon as the existing app logic dismisses the splash.

## Local verification

- Checked the animated file against v11 byte for byte. Its 157 frames total 7,000 ms. No new timer, request to a data provider or change to auth, predictions or service workers.
- 60 tests passed across the Python test modules referencing the loader. The repository contract audit and Node UI regression contract passed.
- Chrome 158 with local fixtures passed 10 viewport sizes in each motion mode. Each loaded one expected image and kept its natural proportions and visible caption. With normal JS startup, the login dialog opened and the splash was removed in under a second on both tested viewports. Local timings only.
- Android install browser checks passed with a process-local WebP MIME registration for the Windows test server. No physical device or production run.
- For the [mobile and desktop screenshots](../../docs/evidence/loader-v11/) the local test held app startup so the boot screen stayed visible. The baseline was 9891110.

## Risk and rollback

The animation adds 10,896 bytes. A fast launch can finish before the first bounce. Revert this PR and redeploy to restore the previous assets, dimensions and URLs together.
