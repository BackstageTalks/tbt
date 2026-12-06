# Redact settlement quarantine from the public Actions log (#2154)

- `reconcile_ledger` printed the whole quarantine object (event_id, expected player IDs, candidate match/winner/player IDs, scheduled times) to the public Actions log (run 47602715407, engine.py:1280).
- Now the log line carries only `warning`, `reason` (fixed category) and `candidate_count`. The full object is still stored on the private ledger row (`settlement_quarantine`), so audit and recovery are unchanged; settlement behavior unchanged.
- Test: test_settlement_quarantine asserts no IDs/times in stdout and that the private row still holds them. Full suite 7433 passed (3 local-only r61 import failures).
- Rollback: revert; never reintroduce identifiers into public logs.
