# Android app link file (assetlinks.json)

- Change: adds `web/.well-known/assetlinks.json` so Android trusts the test app `dev.iscool.blinq` (Trusted Web Activity) for blinq.is-cool.dev, and excludes `/.well-known/*` from the SPA fallback.
- Why: Chrome's "Tap to copy the URL for this app" notification cannot be turned off on the owner's Xiaomi phone for the installed web app; the test APK checks whether an own Android app avoids it.
- Evidence: the fingerprint equals the SHA-256 certificate digest that `apksigner` reports for the test APK. Before the change the live URL returned index.html as text/html. Phone behaviour is not verified yet.
- Risk: low; static file and one fallback exclusion. No model, data, API or UI change. The file holds only a public certificate fingerprint.
- Rollback: revert this commit.
