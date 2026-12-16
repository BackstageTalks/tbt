# #2169: daily read-only CDB coverage audit by tier

**Change:** `scripts/audit_cdb_2026_coverage.py` + scheduled workflow (09:17 UTC) — current-season finished singles by tier (shared `tier_of`): serve+return pair %, all core fields %, per-field %, ALL and ALL_NO_ITF. Job summary table + 90-day artifact. Read-only token, no CDB writes, no provider calls.
**Baseline (history-2026 sha c35fcde9):** ALL_NO_ITF n=23,397 pair 97.9 %, full 72.2 %; ALL pair 76.0 %.
**Tests:** test_audit_cdb_2026_coverage, test_tiers. **Rollback:** delete workflow.
