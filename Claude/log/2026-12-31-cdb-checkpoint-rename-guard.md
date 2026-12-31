# 2026-12-31 CDB checkpoint rename read-back only

- **Incident:** CDB fill run 52867392330 (main facd286e) stopped at a guarded asset rename with GitHub CLI `unexpected end of JSON input`.
- **Change:** canonical CDB only: after that specific ambiguous PATCH response, accept only the unique uploaded asset with the intended name, exact ID and valid digest/size metadata. Never repeat PATCH or accept unconfirmed identity. Journal deletion/reconciliation and startup blocking are explicitly excluded from this PR.
- **Tests:** two new test functions (three executions: confirmed rename, unchanged original, wrong target ID); passed in prior offline harness. Hosted CI must execute actual pytest. No live release action, provider call or workflow dispatch.
- **Rollback:** revert this code-only change; do not retry failed paid run. The existing journal remains subject to a separate copy-based rehearsal and independently approved recovery.