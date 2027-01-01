# Tennis Matchstat quota guard (draft; default off)

Existing production #2819 remains unchanged: the current season receives
priority, prior season uses remaining capacity, the guarded importer stays
NULL-only. Rankings, collect/draws and probe use the same nine existing aliases
and the existing shared workflow concurrency group. This change creates no new
cron, subscription, provider account or data source.

The optional `BLINQ_MATCHSTAT_DURABLE_BUDGET=on` path requires **separate
activation approval**, then applies to *all* Matchstat entry points at once.
Do not enable it until the operator verifies each distinct Free subscription,
hard daily 50 cap, remaining quota, exact provider reset timestamps, extra Free
monthly cap and its scope. RapidAPI's public header documentation
(https://docs.rapidapi.com/docs/response-headers) does not establish that the
additional Free-plan monthly cap is independent across products/accounts.
If scope is unknown or shared between TT/HB/TEN/AllSports, HOLD until one
cross-product account-level budget is available. The opt-in never gives
another sport any of these tennis quotas. Confirm any bandwidth/overage bounds
outside this daily-call ledger before activation; it is not a bandwidth meter.

## Private migration prerequisites (no automatic seed or repair)

Each account needs a private verified ledger in `tbt-data`, loaded by
`tennis_state.State("matchstat-tennis-quota-" + alias)`. Coordinate exclusive
ownership of each provider-window binding with all consumers. Never store raw
secret values or log credential hashes. The private key SHA-256 binds this exact
secret and stops credential replacement silently taking a fresh allowance.
Before seeding, independently verify quota from authorized account evidence
(no trial request), that other consumers are stopped, and that there is no
unaccounted in-flight attempt. The **operator must supply** and independently
review each entry; no migration is performed by this draft.

Required schema fields (types; not actual credentials):

* schema: integer 1; host: exact tennis Matchstat RapidAPI host; alias: one of
  primary, B, BT, D, K, L, M, HBTBT, TTTBT; key_sha256: exact private key digest.
* free_hard_stop_verified and distinct_subscription_verified: true from evidence;
  monthly_scope: verified_subscription; entitlement_ref: reference to that
  private proof; observed_at: UTC epoch seconds of exact verified snapshot.
* daily_limit: 50; daily_remaining: observed remaining integer 0..50;
  daily_reset: exact observed UTC epoch seconds, not UTC midnight assumption.
* monthly_limit, monthly_remaining: observed Free-plan values; monthly_reset:
  exact observed UTC epoch seconds. pending: null only when no unknown attempt.

A unique attempt marker is written with both counters decremented before
transport, CAS followed by exact readback. Another job or crash cannot reuse the
reservation. Only exact successful response headers confirm it. Missing,
malformed or drifting headers, ambiguous transport, auth/429/5xx fail closed:
no retry, no refund, no fallback to another key. Only clean pre-call exhaustion
advances to the next approved account. Both monthly header spellings documented
or seen in practice are checked for agreement when both exist. One prior
verified daily window may advance at its recorded reset; missed/stale windows,
monthly rollover or pending require renewed private proof. This intentionally
does not invent day/month allowance from calendar dates.

Full suite and provider/header proof must be reviewed before activation;
no real requests, ledger setup, DB writes or live changes are part of the PR.
