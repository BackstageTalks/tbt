# 2026-12-15 — API.SH → CDB yield pilot (read-only)

**Change:** manual workflow `apish-cdb-pilot.yml` + `scripts/apish_cdb_pilot.py`: up to 30 one-credit Tennis Abstract calls for players with the most incomplete CDB singles (2015+), strict 1:1 pairing, aggregate count of values that would fill NULLs. Only the single `ASH` account is used: API.SH terms allow one free allowance per person/organisation, so ASH_B/D/K/L/M stay unused.
**Evidence so far:** smoke run 49657519773: Challenger 149/150 complete, two ITF players 0 rows with the ITF filter.
**Tests:** tests/test_apish_cdb_pilot.py. **Risk:** max 30 free credits; no CDB write, read-only token, raw responses not stored. **Rollback:** delete workflow.
