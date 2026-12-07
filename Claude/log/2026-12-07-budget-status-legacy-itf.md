# 2026-12-07: shared budget GET diagnostics and legacy ITF counter compatibility

P0: AUTO runs 47923496535 and 47924164887 returned HTTP 503 before the
canonical CDB lock and provider collection. The latest Azure upload on main
35c9d61 was followed by a failed bracket readback; the budget readback
step was skipped. The exact live storage failure is not yet established.

GET now returns and logs an allowlisted reason without exception details,
ledger content, or credentials. Existing authentication remains mandatory.
Schema 3 with both ITF fields absent starts the separate ITF counter at zero
as explicitly authorized by the owner; existing global/purpose buckets are
preserved. GET does not write. The next normal reservation persists both
fields using the existing ETag CAS and rereads on conflict. Schema 1/2 keep
their existing conservative ITF attribution. Partial, malformed, negative,
over-limit and future ITF counters remain fail closed. Present unreadable
or null payloads never become a fresh ledger. No changes to limits,
pacing, rollover, collection clock, scheduler, feed, or writer lock.

Mock tests cover status endpoint, safe reasons and authentication, both
legacy and current ledgers, GET nonmutation, ordinary and ITF migration,
ETag conflict preservation, storage failure, and corrupt data. Execution
pending CI; no paid calls or production data mutations. Risk: legacy
schema-3 rows lacking attribution may already contain ITF spend; the
owner-approved zero initialization does not reset aggregate spend, and
existing global/provider reserve still applies. Storage failures or other
ledger corruption will continue to return 503 with a diagnostic reason.
Rollback: revert this PR; existing schema-3 rows with both ITF fields
remain readable by the previous code. Production verification: authenticated
GET only, confirm HTTP 200 / ok=true / 14500 / 1000, or record the safe
503 reason in this PR; no secrets or payloads.
