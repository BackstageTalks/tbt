# Offline issued-offer start audit (#1982 / #2064)

- Read-only retrospective over local checksum-bound publication ledger; exact frozen publication identity and scheduled start; local Bratislava issuance date. Public stdout contains only aggregate counts, row findings must remain private.
- Prior CI run 47330061373/job 145031156155 tested branch c14bc0cf39cd89b8533dc04be1b09829a3c57580 merged with main 7b9ac1fa: 6906 backend passed, 3 skipped, 1 warning; targeted 57 passed, browser 16 passed; deploy skipped. New change-note commit CI pending.
- Historical #2057 report: 25 TOP publications 25 Nov–3 Dec, 5 future frozen scheduled starts, 20 unknown, zero confirmed at/after scheduled start, no VALUE/ACES in that ledger scope. This is prior reported evidence, not proof of actual kickoff or complete current coverage.
- Risk: scheduled start is not actual start; missing timestamps and mismatched snapshots remain unknown. No production integration/alarm or Telegram fence is added by this standalone audit. Use private output location only; no provider calls, writes to canonical data, model or KPI changes.
- Rollback: discard draft or revert this isolated PR; no persisted data affected.
