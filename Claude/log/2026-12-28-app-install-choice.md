# BlinQ as an app: a choice by device

Owner request: offer the app on the web, with a choice by device under the sign-in window.

- One card "BlinQ ako appka" with Android, iPhone and computer, under the sign-in window and in Profile. The visitor's device is highlighted, a tap unfolds a short guide. A phone picked on another device shows a QR code of the site.
- Android downloads our own app (`dev.iscool.blinq` 1.0.2, the owner's file, SHA-256 `420debcb…c33e`, signature equal to `assetlinks.json`, only the notification permission, no key inside). It replaces the browser's install prompt there, which leaves Chrome's "tap to copy the URL" notification.
- iPhone gets the Safari steps, which replace the earlier dismissible hint. A computer keeps the browser's install prompt or two steps.
- The footer button opens the same card in Profile. Nothing is shown in the installed app.
- The faint BlinQ logo in the corner behind the sign-in window is gone (owner request).

The file is public, like the site it opens. Checked in Chromium with phone and computer profiles in six languages, not on a real phone. Rollback: revert.
