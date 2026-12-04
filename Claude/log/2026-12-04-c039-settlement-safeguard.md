# C-039.C — targeted morning settlement safeguard

- Issue #2092. Reuse verified stored final matches before a targeted existing RapidAPI event detail contract, max 200 distinct stale published events; existing shared budget/odds reserve.
- Morning path replaces broad stale ACES/DF day sweep; recent enrichment retained. Additional matches are settlement-only, not canonical CDB or training inputs.
- After normal reconciliation, unresolved eligible published commitments aged at least 72 hours use canonical status void, reason void_unresolved plus explicit unresolved_reason; no manufactured winner/grade/stats. Existing KPI VOID semantics unchanged.
- Offline synthetic tests for exact scope/dedup, boundary, 200 cap, shared budget exhaustion, identity conflict, preserved settled rows, repeated void and local reuse. Actual CI evidence pending.
- No paid calls for validation, deployment, merge or data-repo writes. Rollback: revert this isolated PR. Review exact diff before release.
