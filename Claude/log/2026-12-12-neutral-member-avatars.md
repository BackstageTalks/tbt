# #2278 · Neutral member avatars and public tier names

Base main 2145bb17b96b726ae9e8c1d0382f88b61f880a84. Owner follow-up supersedes the original display-name constraint. Internal rookie / pro / elite / legend / goat stay unchanged. Public labels and artwork are Bronze / Silver / Gold / Platinum / Diamond. Admin uses the goat artwork.

The web allowlist owns both labels and paths, independent of published overrides. Stale account maps and marketing overrides are discarded. No account migration. Historical values remain inert. The API accepts the retired input for cached clients without reading or returning its value. A retired-field-only PATCH does not write storage.

## Local verification

- Full tracked text search before found legacy member filenames in UI config, docs and rebuild tests. After, zero references to retired member filenames, selection controls or pair renderer. Both missing_foto player assets and player functions unchanged.
- 94 targeted pytest cases passed. Node syntax, test_member_avatars.cjs and test_player_avatar_fallback.cjs passed.
- Edge component fixture used repository CSS and real render functions with synthetic feed and mocked auth. SK/CZ/EN at 390 and 1440 px, old member paths blocked. Each run decoded 28 images across page, modal, membership, upgrade and admin fixtures. Header renderer switched through all tiers and back to Bronze. Both forms sent only telegram_nick. No horizontal form overflow. No live login or production writes.
- Profile crops in avatars-2278. Local optimizer initially unavailable because npx is missing. Check CI for release tooling. JS and CSS query versions changed. The service worker handles push and does not cache these requests.

## Release gate

Claude review, green CI and owner approval of exact head before merge or deploy. Retain the old binaries until the new stamped deployment has passed a smoke test and cached clients have refreshed. Do not remove player fallbacks.
