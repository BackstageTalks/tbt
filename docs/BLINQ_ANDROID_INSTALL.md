# Install BlinQ on Android

BlinQ uses the same site, account, and online data in Chrome and when installed.
There is no APK download or Google Play listing from this change.

1. Open the production BlinQ website in Android Chrome.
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

## Verify an update without reinstalling

Keep the existing installation. After deployment, open BlinQ online from the
launcher, close it completely and reopen it. The HTML loader should come from
the new web release; it does not wait for Chrome to update the launcher icon.
Compare the release served on the web with the installed app on the same origin.

The Android launcher icon and system splash are WebAPK metadata, managed by
Chrome independently of the website. Chrome may queue the update or ask the
user to approve the changed icon. On an Android QA device, if available, check
`about://webapks` in Chrome and use **Update** for BlinQ to test the existing
installation. Follow the [Chrome Android update steps](https://web.dev/articles/manifest-updates#updates-on-chrome-for-android).
Verify the new icon and system splash without reinstalling, and verify a fresh
installation separately. A home-screen shortcut is not a WebAPK; Chrome's
WebAPK update flow does not update such shortcuts.

When replacing `web/assets/blinq_app.webp`, set the manifest icon's `v` to the
first 12 lowercase hex digits of `sha256sum web/assets/blinq_app.webp`. CI
rejects stale versions. Keep the manifest URL, app ID, launch URL, scope, and
favicon unchanged. Do not clear site data, add a cache-clearing service worker,
or force users to reload active screens to apply an icon change.
