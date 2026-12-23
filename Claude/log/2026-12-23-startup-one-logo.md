# 2026-12-23: startup is one BlinQ logo with a bouncing ball

- **Why:** owner's request: the racket strings looked uneven on the large startup logo, and the logo and the iQ loader should be one picture.
- **Change:** the startup logo is an inline vector with even strings up to the frame and light shading. It rests for two seconds; then its ball goes up, returns from the right, bounces off the ground (with a wave), off the strings and lands on the "i". Repeats while loading. No text.
- **Removed:** the iQ loader (three WebP files, about 437 kB) and the two redirects of its older addresses.
- **Unchanged:** the app opens as soon as data is ready; app icon, header logo and background. Reduced motion shows the still logo.
- **Evidence:** `tests/browser_startup_sequence.py` at 320, 390, 768 and 1440 px. Not verified on real devices.
- **Rollback:** revert the PR.
