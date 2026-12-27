# API.SH extended guarded import route

## Change
- Prepare a separate, default-off main-only manual route in the existing staged-stats workflow. Explicitly reject mixed legacy, Pulse and Matchstat requests; preserve existing schedules, permissions and defaults.
- Require immutable private requests and same-revision successful rehearsal evidence, exact scope and type validation, NULL-only changes, existing global writer lock, physical backup, manifest compare-and-swap and independent persisted readback. A possible partial publication retains the lock for investigation.
- Keep public logs generic; never print private scope details or source records. Preserve the legacy field allowlist and use a separate extended schema.

## Verification
- Offline regression: 418 tests and 12 subtests passed. The suite includes explicit mode isolation, scheduled fallback, immutable input and proof, source integrity, local rehearsal, lock and backup, failure handling and readback. No provider calls, live workflow dispatch or canonical data access occurred.
- Actual corrected current-snapshot counts, production rehearsal and import remain unverified. These require authorized private inputs, a separately reviewed exact proposal and explicit scope approval.

## Risk and rollback
- This is preparation, not a production import. Main-only manual operation and immutable proof are required; the default remains off.
- Before any publication, abort on an uncertain input, changed snapshot or failed lock. After any possibly partial write, retain the owned lock and investigate the verified private backup; do not blindly retry or clear it.
- To disable the route, keep its mode off. Reverting code must not be used as data rollback; any restoration requires separate exact recovery verification.
