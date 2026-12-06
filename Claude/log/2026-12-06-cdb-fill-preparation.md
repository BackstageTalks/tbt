# CDB fill preparation — 2026-12-06

Issue #2169. Adds a typed key-based match/set field registry, exact row fingerprint and conservative private mature-cache replay. Existing rate fields retain their meaning; new count fields are additive. No model, KPI, scheduler, normal collector, or canonical writer changed.

The workflow deliberately permits only a zero-provider-call dry run; raw data and staged rows are never uploaded to public Actions artifacts. Private dry-run evidence has a digest/readback gate. The acceptance gate requires at least 20 real unique linked responses (five per ATP, WTA, Challenger/WTA 125, ITF) and at least 90% source-side observation utilization. The existing public redacted response and synthetic invariants are covered by CI tests; private acceptance and live CDB additions are not yet verified.

Remaining before production: complete replay of legacy and additional verified receipts, full paid collector, persisted cohort/retry state and lane budgets, tournament identity recovery, Matchstat adapter, reuse guarded NULL-only publisher and independent live readback, followed by exact-head review and accepted private tests. This is a draft preparation, not a production-ready harvester or an authorization to write. Rollback: revert this isolated addition; no canonical or scheduler state is changed by a dry-run.
