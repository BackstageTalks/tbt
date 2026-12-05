# #2071 — Prioritize frozen TOP/VALUE winner settlement

- The existing oldest-first safeguard can exhaust its capped event lookups before reaching frozen TOP/VALUE selections. In one checksum-verified private snapshot the 13 outstanding selections for the reported date range were at positions 1153–1389 of 1402 pending events. The bounded priority cohort contained 22 events, including all 13. Position is an offline queue replay, not proof of a historical HTTP attempt. Verified CDB 2026 partition contained none with matching native event or pair/time; 24 already settled controls matched by pair, time and terminal result.
- Move events with pending confirmed frozen TOP/VALUE match-winner publications ahead of the background queue. Keep oldest-first inside each group and the identical contacted-event cap, request accounting, identity, terminal status, evidence-gated VOID and budget refusal rules.
- Offline: reproduced both ordering regressions before the fix; 42 settlement, morning issuance and workflow-security tests passed. No provider traffic, dispatch, merge, CDB or ledger write. Natural readback still required for any recovered result.
- Rollback: revert queue order. Old background events can still use capacity after the priority group, but may be later in a saturated run. Do not equate prioritized events with successfully retrieved results.

## Keep other confirmed markets ahead of the legacy queue

- TOP/VALUE winner remains first; other confirmed frozen publications (including LOCKS and supported stats markets) come next. Oldest-first is preserved within each group. No change to the 200-event limit, morning timing, external schedules or day gapfill.
- Tests: reproduced two more ordering regressions on the previous PR revision. Then 67 settlement, rollover, hourly, morning attestation and workflow-security tests passed offline. Regressions cover a capped confirmed result staying pending and being selected on the next eligible pass, and exhausted budget keeping a statistics publication pending without VOID. Prior exact-head CI: 47541083037; this revision requires its own CI.
- Rollback: revert this PR to restore the prior ordering, without changing issued rows or budgets. Production recovery still requires exact result evidence.
