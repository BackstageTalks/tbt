# C-050 / #2158: keep extras verifier input off public Actions artifacts

The existing public artifact list selected the per-match extras input. The writer, independent verifier and private hourly summary now use one runner-local name not selected by the artifact manifest. Public rejection logs report only count/reason type; public verified output reports aggregate counts by endpoint and availability, not event identities or quote data. No change to scheduling, CDB schema, budget, or permissions.

Local: 96 tests covering positive and unavailable synthetic readback, public proof/manifest safety, private summary, fallback/lock invariants and schedules. No paid calls, CDB publication or direct deployment by this patch. Review past extras artifacts separately; no inference of prior disclosure from source alone.

Rollback must not restore public per-match inputs: keep this privacy guard, and if needed revert the scheduling feature separately.


Review #2409 · Rebased on 594139874. Retain focused regression tests and recheck current main integration. CI pending on this revision. Risk: integration regressions. Rollback: restore 826a76e056a1e27625a8f7ea8c6d330eb431a9d8 after checking branch head.
