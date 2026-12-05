# Remember selected public-language translation

- Use the browser-reported supported device language when there is no explicit choice; Slovak remains the fallback. Only the existing language selectors save an explicit preference on this browser. Supported URL language wins for that visit without changing the saved preference; unsupported values and unavailable storage are safe.
- No changes to the manifest, service worker, access, published content, translation text, or Admin. Public/account language is presentation only.
- Local proof: Node syntax, frontend contract, and locale selection/relaunch checks. Updated hosted Chromium contract covers a clean manifest launch, automatic EN/CZ and SK fallback, selection, a fresh same-origin launch and URL override. On-device installed-PWA verification remains open.
- Rollback: revert this frontend change. The local language preference can remain unused.
