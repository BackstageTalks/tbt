# One-time read-only dedupe audit

- Scope: only a push to uniquely named temporary research branch; never main or cron. Exact main source f02dc5f, existing checksum-verified download, stage, local rehearsal/readback and local restoration. No canonical write or lock, no sports provider requests. Only aggregate counts in Actions log; private sample and stage evidence in new private research release.
- Evidence: compile/audit fixture and inspect workflow gate. Actual run and SHA must be verified before trusting counts.
- Risk: bounded GitHub runner and shared GitHub quota; defer if stable verification fails. No credentials printed, private release visibility explicitly checked.
- Rollback: close/remove temporary branch after audit, preserve private evidence. No production changes.

- Operator explicitly approved the isolated read-only workflow on 24 Dec 14:35 CET. Canonical CDB mutation remains prohibited.
