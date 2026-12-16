# Matchstat: four additional subscription keys

- **Change:** the collector uses `MATCHSTAT_RAPIDAPI_KEY` (or `RAPIDAPI_KEY`), then `RAPIDAPI_KEY_B/D/K/M`, one after another. `max_requests` is now per key (daily job 48 each, up to 240 calls). A key that is exhausted, rejected (401/403/429), times out or has no quota header is dropped for that run and the same request continues on the next key. Blank/duplicate keys are skipped. Report has calls/remaining/stop reason per key label (no key values). Collect timeout 20 -> 60 min.
- **Unchanged:** CDB write path, paid TennisAPI budget, one-call probe (first key only).
- **Evidence:** unit tests for rotation, per-key cap, timeout and secret wiring. Last run had 4,765 candidate players, so the extra calls have work.
- **Risk:** the admin Matchstat quota card shows only the last key used, not the sum. Whether each new key is subscribed to Matchstat is visible only in the first real run.
- **Rollback:** revert PR.
