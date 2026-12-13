# Admin API quotas · #2312

Base 2942f7825b2c04ff7a6fe639950aeed6e95435ec. System formerly showed only the shared TennisAPI register. The new Operations → API view links from that diagnostic, loads on demand and polls private storage every minute while visible. Screenshots use synthetic data in Chrome with a stubbed session and the real admin renderer.

| Size | Before | After |
| --- | --- | --- |
| 390 | [System](../screenshots/admin-api-quotas/before390.png) | [API](../screenshots/admin-api-quotas/after390.png) |
| 1440 | [System](../screenshots/admin-api-quotas/before1440.png) | [API](../screenshots/admin-api-quotas/after1440.png) |

## Inventory and evidence

- TennisAPI PRO uses the shared status for plan, cap, headroom, ITF subset and provider clock. Reservations and provider response headers are separate. Missing headers never turn reservations into billed traffic.
- PropLine production and distinct supplemental B/M/K/D use daily headers and the 1,000 plan. The existing account selector excludes duplicate credentials. Different workflows reserve different amounts. The nightly closeout, odds snapshots and stats harvest supply observations.
- Matchstat bulk uses Tennis API ATP/WTA/ITF, including a fallback credential. No second confirmed independent allowance is assumed. The legacy ledger also recognizes AllSportsAPI2, Tennis Live and Tennis Predictions. These are listed for visibility with no assumed active plan. Credential ownership cannot be proven from source alone.
- Existing data, CDB fill, odds snapshot and Matchstat jobs publish compact private snapshots at job end. An authenticated internal POST is added only when a sample exists. No extra provider calls. No GitHub reads from the panel. Coverage excludes clients outside those jobs. A failed upload, absent observation or a gap over 60 minutes may leave unknown or stale data. Provider-day changes never synthesize zero usage.
- The latest fully verified hourly summary gives persisted CDB fields per verified attempt for that run only. Otherwise private spool evidence can provide nonempty responses per attempt, excluding cache hits and deduplicating event IDs. No unverified CDB attribution.
- Private settings use version checks plus conditional table writes, keeping the last 32 audit entries per pool. Monthly anchors clamp to month end. DST gaps advance by the gap and folds use the first occurrence. Reporting settings never enter production guards. A clock migration would require a separately approved coordinated cutover of all writers at a confirmed boundary.

## Validation and rollback

Local fixtures only. 19 quota tests passed. Wider Python selection on Windows had 167 passes and 11 failures. Identical failures reproduced on clean base in API ledger (POSIX flags and symlink permission) and Matchstat past-match pairing. Eight Node admin suites passed, as did syntax checks and repository audit. Chrome exercised side navigation and mobile select, form draft retention, save with mocked response, efficiency display, removal abort and viewport width. No authenticated production check, real provider requests, production mutations, feed, model or scheduling changes. Revert this PR to remove UI, routes and observation hooks. Private reporting rows can remain inert. Require green CI, Claude review and owner approval of the exact revision before merge/deploy.
Follow-up after CI 49120784296 moved authorization directly into each route and kept usage archival last. All 99 targeted auth, quota and archive checks and all Node commands in the frontend CI step passed locally.
Run 49121420022 passed backend and Node checks. Updated the navigation regression to expect one additional tab and guide link, test API interaction and verify abort. The expanded browser audit passed locally at 390, 768, 1280 and 1440 px.

## Owner follow-up · merge readiness

GitHub blocked the public-repository pull_request_target trigger before scheduling jobs (run 49122194923). Use pull_request with the existing same-repository branch filter, read-only permissions, no checkout and no PR code execution. Only supply the existing disable token when auto-merge is set. Owner confirmation remains required. No organization or repository policy change. Reverting this workflow edit would restore the blocked trigger.
