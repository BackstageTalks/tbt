# Remove retired web assets

- Base: `ba87a0cee82d4326111aafa52a326198b40cc13a`. Owner explicitly requested removal of four legacy assets in one PR after the replacement PRs #2320 and #2323 were merged.
- Removed files: `web/assets/blinq-app-192.png` (12,720 B), `web/assets/blinq-app-512.png` (27,798 B), `web/assets/blinq-loader.gif` (371,198 B), `web/assets/blinq_background.webp` (54,232 B). Total reduction in the checked-out asset tree: 465,948 B.
- Read-back at base confirms the PWA manifest uses `blinq_app.webp`, the loader HTML uses animated `blinq-loader.webp` and static reduced-motion `blinq-loader-static.webp`, and the two old loader/background paths have exact Azure SWA redirect rules. The canonical WebP assets are unchanged. Existing repo audit, asset tests and Android browser install contract refer to the replacements. The merged PR #2323's CI passed. No source, configuration, layout, data, API or model changes in this cleanup.
- Risk and remaining gates: old cached PWA manifests may still reference retired PNG icons. Production deployment of the replacement revision is not yet confirmed; confirm release and redirects, full CI after actual removal, visual/device checks as appropriate, Claude review and explicit owner approval of this exact revision before merge/deploy. No claim of production success or complete dependency scan until verified.
- Rollback: restore the four exact blobs from the pinned base revision or revert this PR. No asset redesign or compression performed.

## Follow-up to CI and Codex P2 review

- CI run [49155484617](https://github.com/BackstageTalks/tbt/actions/runs/49155484617) at head `b9086e0d602fc7c959b9398fa0a6f9e914a8e263`: repository audit passed, backend suite 7894 passed, 1 failed, 3 skipped. The sole observed failure was the asset existence assertion in `tests/test_firebase_rebuild_contract.py:27` requiring the retired background file. Codex P2 review independently identified the same issue.
- Updated the historical asset-presence contract to require the canonical `blinq_page_background.webp` instead. All other assertions unchanged. No runtime source, asset, model or configuration changes. New CI, review and production checks remain required; no merge or deploy authorized.
