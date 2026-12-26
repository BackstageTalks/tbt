# Bounded prior-empty event probes (#2691 / #2440)

**Change:** Retain 20 unproven deferred probes, diversify deterministic event-month buckets, learn new responses, and recover only evidence-cleared rows within recovered buckets. Keep ordinary priority, existing limits, NULL-only validation, retry/cooldown and writer lock. Report yielded exploratory and recovered candidates distinctly from actually paid attempts.

**Evidence:** Four existing and four new tests pass on exact source dependencies, including same-event/day recovery, unrelated bucket isolation, month boundary, stale positive and small queue. Synthetic calendar-transfer control confirms a yielded candidate can be unasked/unpaid. The patch does not change the overnight calendar transfer path. No new provider calls or CDB writes, no proven live yield increase. Full CI and exact Codex review pending.

**Risk:** More conservative recovery could defer some valid rows; future existing retry windows remain. Compare actual additions/call, cohort coverage and stop reasons on a bounded natural run without widening the exploratory cap.

**Rollback:** Revert the exact squash merge; preserve current quota/reserve and lock policies. No canonical deletion or overwrite.
