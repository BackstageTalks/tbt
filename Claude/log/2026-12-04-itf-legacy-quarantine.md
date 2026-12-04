# ITF legacy quarantine (C-031 / #2065)

- Change: distinguish checksum-read, report-reconciled old surname-only staging batches from current batches; quarantine only positively identified legacy envelopes and exclude from both age gate and import selection (including --all). Uncertain batches remain pending; new format keeps 48h protection. No deletion or receipt for quarantine.
- Identity: nonnumeric canonical marker IDs are not provider event IDs; numeric conflicts, mismatch markers and full source-event proof remain mandatory as before.
- Tests: synthetic regression cases added in tests/test_itf_staging_auto.py. Local complete suite unavailable (workspace cannot resolve GitHub); exact branch CI and change-note checker still required before review. No production execution claimed.
- Risk: reading and verifying unreceipted gzip/report assets adds GitHub read traffic; unreadable, incomplete or mixed data remains fail-closed. Empty ambiguous batches stay pending. CLI/status JSON includes aggregate legacy count and age. The private Admin endpoint validates an exact six-field v1 envelope; publish_status retains that wire contract (legacy metrics remain in the CLI/file report). No backend or frontend schema change.
- Rollback: discard this draft branch/PR before merge; if later approved and merged, revert code commit under normal reviewed procedure. No canonical or staging data changed.
- No workflow, configuration, model, KPI, release, provider/API or dispatch changes. Re-proof of legacy archives is design-only, separately owner-approved.
