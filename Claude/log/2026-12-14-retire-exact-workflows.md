# Retire three obsolete exact one-shot Actions entrypoints

- Base: `bbbf6e6b6994dcada4d23849d1673dc6f415f965`; 161 active workflow definition files before, 158 in proposed tree (−3). No claim that all remaining files are necessary.
- Evidence: PRs #1465 and #1484 merged 2026-11-08; both workflow jobs require their exact historical PR head branch and only listen for pull requests. The pinned orphan-lock owner run 47691501983/1 is terminal failed and the current lock ref differs from the old script pin (read-only metadata comparison). The recovery workflow is manual-only; do not touch the live lock.
- Preserve scripts and tests. The historical triage YAML is relocated byte-for-byte outside .github/workflows and its existing no-writer/no-provider test reads the archived fixture. The recurring Mayo readback, CDB global lock validation and all protected production paths remain unchanged.
- Tests/evidence: reviewed the three trigger/gate contracts, relevant targeted tests and global writer coverage inventory. Code search returned incomplete results; full local git grep (both repos), external cron dependency check and complete CI are required before merge. No tests or production jobs run locally; no paid API or CDB write performed. No owner approval or Claude review claimed.
- Risk: unseen external references or tests expecting the former path; fail closed on any dependency. Rollback: revert this PR; do not execute the old recovery pin.


Review #2409 · Rebased on 594139874. Run 49347348255 referenced two retired definitions. Assert both absent from Actions and retain all active token checks. CI pending on this revision. Risk: integration regressions. Rollback: restore f646d7db62da577efb1db1b79e35b7cd170b6c15 after checking branch head.
