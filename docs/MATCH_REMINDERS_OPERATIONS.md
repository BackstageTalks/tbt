# Match reminders (C-018 / #1989)

Prepared against the existing BlinQ Web Push installation. The webpage only registers
the browser endpoint and saves explicit account consent. The client never schedules an
alert. Once enabled, the most recently opted-in device is the account's destination.
A different device may disable the account preference, then opt in on that device.
Closing the app keeps notifications enabled; signing out unsubscribes that browser.
On iPhone/iPad with iOS/iPadOS 16.4+, install BlinQ on the Home Screen, then open it
from there ([WebKit](https://webkit.org/blog/13878/web-push-for-web-apps-on-ios-and-ipados/)). Operating system settings, network, and force-stopping a browser can
still prevent device delivery.

Only current, exactly issued TOP, VALUE, player Aces O/U and ACCA accessible to the
actual Firebase account qualify. The current effective member config and stable
daily allocation are applied; a stale/degraded status feed fails closed. Display the
latest verified scheduled start and suppress known live, canceled, terminal or
started matches and any scheduled kickoff already reached. For events not observed
live, the deployed fixture time is still a schedule, not proof of actual kickoff.
No provider call is added. An atomic durable user × fixture × lead claim is written
before sending, so retries cannot duplicate a notification. An ambiguous timeout is
not retried. Credentials for expired (404/410) subscriptions are removed; the
previous lead preference is retained while OFF. Names/category plus event deep link
are sent only to that user's opted-in browser. The link rechecks normal app access.

## Owner setup, not executed

1. Deploy the reviewed code in the usual BlinQ web/API workflow. Preserve existing
   Firebase access, VAPID `BLINQ_WEBPUSH_*`, durable Azure/Firestore admin storage,
   and `BLINQ_LIVE_WORKER_TOKEN`. Do not add a Secrets value to Git or pass it as a
   process argument. The new feature flag defaults OFF; set
   `BLINQ_MATCH_REMINDERS_ENABLED=true` on the existing SWA API environment only
   during owner-approved setup. This patch changes neither Variables nor Secrets.
2. The current managed SWA Functions backend supports HTTP triggers only
   ([Microsoft](https://learn.microsoft.com/en-us/azure/static-web-apps/apis)).
   The existing 30-minute Match Status job also cannot send at kickoff. Wire
   **one independent server-side caller** using the existing authorized scheduler
   if it supports **continuous 30-second or 1-minute ticks**. Treat each invocation
   as a separate task, with no redirects, no page timers, and no new provider
   request. Use `python3 scripts/run_match_reminder_tick.py` from the exact reviewed
   checkout, with the **existing** worker token supplied in the scheduler secret
   environment and outbound HTTPS to the pinned BlinQ SWA origin (the client
   logs only counted outcomes). Do not point the client at a different origin.
   Verify the caller starts every 30 or 60 seconds, does not overlap by design,
   and alerts on 503 / a missed cadence. GitHub Actions' scheduler and a 5-minute
   timer alone cannot satisfy the final-minute option reliably. Where the external
   scheduler cannot run this often, provision a small separate standard Azure
   Function (not the managed SWA API) with a 30-second NCRONTAB schedule
   `*/30 * * * * *`, supplying the same worker secret from its owner-managed
   deployment environment and calling this client once per timer invocation.
   Existing Match Status and LIVE schedules/quotas do not change.
3. Three distinct healthy durable ticks, with gaps ≤75s, are required before the
   switch can opt in; a stale or unhealthy source makes it not ready. Leads
   15/30/60 retain the requested 5-minute late tolerance for scheduler blips.
   For 0 min send during the final 60 seconds before scheduled kickoff only, never
   at/after the recorded start; the UI labels this “At the scheduled start” and
   notes possible delivery/schedule variation. Short push TTL and a service worker
   expiry check suppress delayed alerts. Neither scheme promises exact OS delivery.
4. Capacity is deliberately bounded per tick (first 300 active preference rows
   inspected, max 80 eligible attempts via 8 concurrent sends, 25-second internal
   start budget). On overflow report `capacity_limited` as HTTP 503 rather than
   silently claiming that all matches were notified. Check the observed supported
   member/fixture volume before broad enablement. Grow via sharded due work / a
   durable dispatch queue before reaching limits; do not increase paid tennis API
   spend to compensate. Keep receipts for the life of fixture identities and
   monitor table growth (records contain hashes and timestamps only).
5. Verify before saying deployed/working: aggregate scheduler receipt plus one
   genuine **scheduled** notification on an opted-in Android/Chrome device with
   BlinQ closed. Also check a physical desktop and Home Screen iOS PWA before
   making claims about those installations. The in-app test only proves that the
   Web Push service accepted a send, not actual delivery. Exercise the expiry,
   overlapping retry, moved fixture, revoked access, and disabled-device cases in
   staging. If any gate fails, disable the feature flag and stop the scheduler;
   retain user preferences and durable dedup claims.
