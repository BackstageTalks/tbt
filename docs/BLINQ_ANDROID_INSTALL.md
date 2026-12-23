# Install BlinQ on Android

BlinQ uses the same site, account, and online data in Chrome and when installed.
There is no APK download or Google Play listing from this change.

1. Open [blinq.is-cool.dev](https://blinq.is-cool.dev/) in Android Chrome.
2. Tap **Nainštalovať BlinQ** if offered on the sign-in screen or in the footer.
   If absent, use Chrome's **⋮** menu and choose **Install app** (it may be
   under **Add to Home screen**). Chrome decides whether/when to offer installation.
3. Confirm in Chrome, then open the BlinQ icon from the launcher. Sign in if
   needed. A network connection is required to load fresh predictions and odds.

## Release verification

Run `python tests/browser_android_install.py` with Playwright/Chromium installed
(or set `BLINQ_BROWSER`). The test uses a local site and fixtures only. Chromium
validates and reads the real manifest and logo files. The JavaScript prompt
lifecycle is simulated because normal Android installation dialogs and WebAPK
creation cannot be exercised by the desktop Chromium runner.

After deployment, on a physical Android device verify installation from the
production origin, the launcher icon and first launch, relaunch after Chrome is
closed, and that no old predictions or odds can be reopened while disconnected.
Do not enable push as part of installation; it remains a separate member action.

## App icon

Every manifest size shows the same iQ artwork with the round racket. Launchers and the Android startup
screen pick by size, so a different image at one size can become the app icon,
as the 512 px wordmark did. An installed app takes the new icon only after the
browser refreshes it, which can take a few days; reinstalling is immediate.
The full BlinQ logo belongs to the page's own startup screen (`#bootSplash`),
never to the manifest.
