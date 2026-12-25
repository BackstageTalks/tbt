# CDB: plan for stored indoor clay matches

- Change: `scripts/cdb_indoor_clay_plan.py` lists stored matches labelled "Red clay indoor" whose surface is indoor hard. It reads a downloaded copy only.
- Why the label is not enough: `match_facts` copies the tournament's current surface into an old match when the event has none. Linz 2025 was played on indoor hard (WTA), moved to clay in 2026, and its 45 matches carry the clay label.
- Guards: a match is planned only with its own receipt inside a checked official edition (at most 15 days): our IDs, time, round and winner, a saved official source with its SHA-256, and the official names, winner and court ("Clay - I"). The names must fit in exactly one orientation.
- Guards: any stored flag or court text with another material or outdoor refuses the match. The rehearsal rebuilds the plan and stops when it or the input differs.
- Guards: partitions must match the manifest, match IDs must be unique across all years, and all rows of all years are validated before the first file is replaced. Only `surface` changes.
- Evidence: 487 labelled rows on the CDB of 24 December; without a confirmed edition all 487 are held and 0 planned.
- Risk: none, no workflow and no upload. A real write needs the owner's consent, a fresh backup, the writer lock and a remote readback.
- Rollback: revert this commit.
