# CDB: plan for stored indoor clay matches

- Change: `scripts/cdb_indoor_clay_plan.py` lists stored matches whose own provider text is "Red clay indoor" and whose surface is indoor hard. It reads a downloaded copy only.
- Guards: match ID, time, tournament, both players, surface, indoor flag and the raw text must be unchanged; any other material or an outdoor witness refuses the row. Only `surface` changes, `indoor` stays true.
- Evidence: 487 rows on the CDB of 24 December (2022: 80, 2025: 182, 2026: 225), none refused. A rehearsal on a copy changed 487 and left 0.
- Why: data correctness. A measured gain in accuracy was not found (487 matches, interval across zero).
- Risk: none, no workflow and no upload. A real write needs the owner's consent, a fresh backup, the writer lock and a remote readback.
- Rollback: revert this commit.
