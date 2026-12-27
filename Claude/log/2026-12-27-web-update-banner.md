# Web update banner

Compare the running install script's stamped deployment ID with the public deployment marker on resume, reconnect, BFCache restore and every 15 minutes while visible. No launch request, minimum one minute between normal checks, eight-second timeout. Reload only on user action. Dismissal is per deployment in this tab. The Android package is unchanged.

Chrome and Playwright WebKit simulated a live deployment, dismissal, later release and one-click reload retaining the URL and local storage. Chrome also passed Android install, iOS hint/offline, push and static-cache checks. Screenshots use the public login with local assets and a simulated marker. No physical device testing.

Risk: any deployment with a different SHA can prompt, including backend-only changes. Reload discards unsaved form edits. Revert this PR to remove the prompt and its CI check.

## Mobile navigation follow-up

Only the update bar position changes for non-Admin phone/tablet widths (<=900px). Reserve 80px plus the bottom safe-area inset, preserving desktop's 16px offset and the original colors/controls. No JS, data, model, membership or permission changes.

Offline browser fixture loads the actual index DOM, its linked CSS, and the original install script; all other app/auth scripts and external traffic are disabled. The exact existing branch `9070ce8` reproduced 48px of overlap on 360x800 and 390x844; the candidate leaves 16px of clearance in both. At 390x844 with an emulated 24px bottom safe-area inset, clearance changes -24px to +40px. At 1280x900 the bar remains 16px from the viewport bottom and screenshots are identical. Chromium 151.0.7922.34 passed these cases and the existing edit-retention/dismiss/reload tests. Real phone not measured.

Reproduce: `BLINQ_UPDATE_SCREENSHOTS=path/to/evidence python tests/browser_web_update.py` (optionally set BLINQ_BROWSER to a compatible Chromium executable). Risk: fixed clearance assumes current 64px mobile-tab height and 8px legacy margin; the new geometry regression guards both the real 360/390px mobile cascade and desktop. Revert the follow-up commit to restore the prior offset only.
