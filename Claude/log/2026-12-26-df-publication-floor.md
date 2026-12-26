# Double-fault publication floor (#2687)

**Change:** Apply the existing publication odds floor before ranking double-fault quotes rather than discarding an otherwise eligible later complete pair. Require exact same book/source/market/time and certified pair. No new provider calls, threshold, model, settlement, or permissions changes. Add aggregate funnel diagnostics only.

**Evidence:** Six exact previously reviewed source/test blobs and normalized diffs preserved on current main in `a382f7ef1854c18f176a8eaa4620d5b563a1d90c`; full CI 51914703457 passed, 16 independent focused checks on prior identical code. New note-only head CI and exact Codex review pending. This proves code checks, not production offer availability or profitability.

**Risk:** Incorrect quote pairing could reveal an ineligible market; strict pair identity, existing price/probability/EV and source constraints remain. No canonical write.

**Rollback:** Revert the exact squash merge. Existing data and filters remain authoritative.
