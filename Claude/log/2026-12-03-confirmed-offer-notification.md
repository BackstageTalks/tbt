# Confirmed daily offer push (#2051)

Phase 1 uses a separate, explicit offer subscription; existing LIVE/INFO, reminders, and Chrome notices are unchanged. Mounting the account control only reads preferences and never asks permission or subscribes automatically. A trusted release sync stages one private intent before durable serving authority. The normal worker drains only a fresh offer on the actual Bratislava betting day, with exact authority and current recipient access checks. Zero-delta recovery only continues an existing intent. Durable atomic per-device claims make interruption and ambiguous transport terminal with no automatic replay. The generic lock-screen text discloses no picks or membership data.

Release and worker support are dormant until separately authorized feature activation. No setting, VAPID key, production state or workflow was changed outside this source diff; no live sends or provider calls. If staging storage is unavailable, issuance still succeeds while notification delivery fails closed. Rollback: leave the feature off; do not clear attempted receipts.

Evidence: offline outbox, endpoint, reminder coexistence and explicit browser-consent simulations; repo contract audit. Existing production browser delivery is not proven. Before enabling, review branch proof and eligibility, and use only a separately authorized closed-app device acceptance test.

### C-042 integration

Merged current main `642c34cf8e1705dda07c0b61512ffbe7f9df9cb8` into the draft branch without changing activation. The historical #2053 hosted run [47184324324](https://github.com/BackstageTalks/tbt/actions/runs/47184324324/job/144532132397) stopped before backend and frontend tests because the required private comparator bundle had no manifest. The same canonical release check later passed on [47509875051](https://github.com/BackstageTalks/tbt/actions/runs/47509875051/job/145642471155) for a different PR. The check remains mandatory on this PR; this is not evidence that the revised notification head passed hosted CI.

On the integrated tree, 46 offline Python tests passed (offer outbox, reminders, media push and workflow security). The offer-control, match-reminder service worker, static cache/push navigation and repository contract checks passed locally. No remote configuration or data was changed and no notification was sent.

The first full local run found a real branch regression (1 failing, 7,093 passing): the new offer-controls script used a standalone cache revision. The HTML reference now joins the shared `v=7360&p=61` release revision, fixing the release/cache contract without enabling notifications.

- C-042 hosted CI on code head `a209c33d96d4dfdaeb433418f077bd33343e27bc`: [run 47512755578](https://github.com/BackstageTalks/tbt/actions/runs/47512755578) passed the full backend pytest step. The browser check and overall CI must be verified on the final exact revision after this documentation-only update.
