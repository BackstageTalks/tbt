# AllSports shared route/adapter cutover (stacked research draft)

This extends #2821 with a registered default-OFF internal POST endpoint, exact
host no-retry client and pure seed-plan validation. Neither caller workflow
is modified. Both `ALLSPORTS_SHARED_QUOTA_ENABLED` and
`ALLSPORTS_SHARED_QUOTA_MIGRATION_READY` must be `true` for the server to
consider a request; clients independently default OFF. Three separately scoped
tokens are required, one per repo. Central registry contains verified
subscription-slot/credential-proof mapping; no raw credential is transferred,
stored or logged by the control plane. Control transport is HTTPS to the
exact BlinQ endpoint; provider path is restricted by repo and exact host.
Client must terminate whole run on Stop (no alias rotation, retry, direct
provider fallback, alternate URL, redirect or legacy local-guard fallback).

## Cutover evidence, not activation
- Today TT 2024/25 remains on existing coordinated collector; HB and TEN do
  not use AllSports in parallel. No flags configured here.
- Independently review #2821 and this stacked draft. Verify actual 9
  subscription identities including any shared subscriptions, private token
  provisioning, current provider entitlement/headers and account-wide usage.
- Verify gateway Free monthly scope and bandwidth/overage risk. If there is a
  common monthly quota across products, implement and test the corresponding
  central aggregate reservation before cross-product use; this draft proves
  AllSports per-subscription provider-window quota only. A capacity estimate
  is not permission or recurring entitlement proof.
- Quiesce legacy collectors/locks and read back all in-flight usage. Pure
  `migration_candidates` accepts only all registered-account observations
  with verified legacy stop/monthly/bandwidth, measured within 15 minutes
  and reset at least 120 seconds away. It **does not write** seed rows. A
  separately authorized migration must use create-only/conditional exact
  readback, not overwrite pending/held rows. Unknown balance stays held.
- Vendor the exact client source in TTBT2 and HBT2 and pin SHA in review.
  Change each approved collector entrypoint so every provider request goes
  through it, `Stop` ends the run. Prove with fixture that no direct request
  remains and no legacy workflow can run after migration. Keep existing
  #46 provider headers/local research protections until separately reviewed;
  do not apply this stack over #46 or tonight's active collector.
- Activate server/client flags and time windows only after owner approves
  exact code, binding registry, migration and cron plan. Failure leaves
  collection OFF. Do not silently restore legacy path.

Tests: 7/7 simulated wire+route+seed-contract tests, plus prior #2821 9/9
synthetic core. No Azure live transport, provider calls, DB writes or flags.
