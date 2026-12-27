# Issued web parity: aggregate exact identity membership

Local candidate on main `9e6043046030e25d0c74ae4960ff6f916792da39`.

- **Change:** Add seven fixed aggregate exact-identity membership masks for the three existing eligible indexes and fixed runtime-source buckets for site-bearing masks. Include issued-only and ambiguous keys once in this separate census. Existing settled comparison scope, status, counts, eligibility, and fully-proven inputs are unchanged. Public log contains counts only, never raw identities, hashes, prices, or arbitrary runtime-source labels.
- **Test evidence:** 38 exact existing test cases and 6 new census tests passed by direct Python invocation (pytest unavailable; all original parametrized cases expanded locally). 1,500 seeded before/after reports retained identical old fields and unchanged inputs. Synthetic same-vs-disjoint gaps, seven masks, pending-only, ambiguity, ineligible/malformed evidence, and fixed redaction schema covered. CI and production readback remain unverified.
- **Risk:** Additional aggregate keys and a small bounded-day key census incur additional transient CPU/memory in this log-only diagnostic. Runtime-source bucket is an observed label, not evidence that archive or overlay produced the row; source attribution still requires a separately scoped read-only check.
- **Rollback:** Revert this local code/test/note change, removing additive diagnostic fields. No provider requests, workflows, CDB writes, entitlement, model, settlement, or deployment behavior changed.
