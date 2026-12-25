# The same start in every browser

- Why: owner's request of 25 December: the start as in the installed Android app, the same everywhere.
- Change: one plain colour behind the startup logo in browser tabs, on computers and in the installed app; the background picture no longer fades in. Phones use the 235 px logo of the installed app; computers keep 340 px.
- iPhone: a home screen icon and startup images for 12 screen sizes, drawn from the start screen itself by `scripts/build_ios_start_images.py`. Before, iPhone had neither. Only an iPhone downloads them, and only the one that fits.
- Checked in Chromium, Firefox and WebKit (the engine of Safari) at 390 and 1440 px: logo size, place, ball path and landing are identical. Signed-in start in the same simulation, before -> after both start changes of today: Chromium 2.5 -> 2.0 s, Firefox 2.7 -> 2.2 s, WebKit 2.9 -> 2.4 s.
- Not verified on a real iPhone. The status bar heights behind the images are known values, so a shift of a few pixels is possible. An iPhone that already has BlinQ on its home screen needs it added again.
- Rollback: revert this commit.
