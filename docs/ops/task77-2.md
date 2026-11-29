# Task 77-2 — PREPARED

Base inspected: `e14cf4c9f90769cb966735e50e8b2635da66fbb0`; apply only after #1920 is merged and green.
No public offer/KPI/model changes, no provider calls or CDB writes during preparation.

Confirmed code gap: documented provider-1 `marketId=1`, choices `name=1/2`, may be missed by a name-only walker; marketId 11/12/15 must never be promoted to winner. Native two-way complete non-live unsuspended market only, no new API calls. Legacy name-based envelope retained. Event echo mismatch rejected. The exact provider 28–29 Nov response is unavailable: fixture reflects documented shape, not a real captured quote. Other zero-coverage routes: no eligible future candidate, max-events cap, missing/wrong prefetch timestamp, cached empty response, HTTP 204/401/403/404/429 or transport exception, shared budget/per-run/header reserve, post-start price, incomplete/suspended or mixed-source choices, invalid decimal odds, unresolved player selection and publication/source gates. Existing reports expose counters; native reasons added. Numeric 1/2 uses existing provider home/away orientation; reversed upstream prediction order requires real payload evidence before changing that mapping. No historical prices rewritten.

Tests: `PYTHONPATH=api:scripts:. pytest -q tests/test_native_winner_77.py tests/test_market_selection.py` (full integration pending).
Revert: reverse this patch; old name-only parser restored. Never backfill historical issued quotes from this change.
