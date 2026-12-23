# App icon: the original iQ artwork again

- **Why:** #2512 put the BlinQ wordmark into the manifest as the only 512 px image. Launchers picked it as the app icon.
- **Change:** all manifest sizes use the iQ artwork of #2495 (owner's choice); the 192 px file is scaled from its 512 px original. New query string so browsers fetch them. The unused wordmark image is removed.
- **Unchanged:** favicon, notification icon, in-app logo, loader, app identity and start page.
- **Evidence:** `tests/browser_android_install.py`. The installed icon on a real device is not verified; it changes after the browser refreshes the app.
- **Rollback:** revert the PR.
