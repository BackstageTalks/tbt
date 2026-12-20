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

## Android startup artwork

The manifest has iQ launcher artwork up to 192 px and the original BlinQ
wordmark at 512 px. Chromium chooses by size, not by an explicit splash-only
manifest field. On the Chrome Android phone path (48 dp launcher, 128 dp splash
target), density > 1.5 and ≤ 4 should select different artwork; other devices
can legitimately choose the same image. Verify the existing installation's
launcher and cold startup after Chrome refreshes the WebAPK, and check a fresh
installation separately. Installations from the old Azure domain cannot change
origins via a manifest update; the manifest ID, scope and start URL remain
origin-relative. Roll back the manifest if the compact icon changes adversely.
