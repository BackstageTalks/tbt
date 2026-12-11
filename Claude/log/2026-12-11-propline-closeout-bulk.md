# PropLine nightly closeout – bulk odds + quota use

Observed (runs 48657693900, 48415483568): 190–320 PropLine calls on exact-gap stats, then stop at `evening_archive_quota_reserved` with ~195 unused; the night odds part never ran (it came after stats); CDB publish `VERIFIED_NO_NEW_MATCHED_CELLS`. Evening archive used 1 request but required >=150 left.

Change:
- Odds first via ONE `GET /sports/tennis/odds?markets=…` (all events, props included) instead of `/markets` + `/odds` per event (2 calls/event). Per-event `odds` records are still written from the bulk payload.
- All remaining budget then goes to the existing exact-gap stats + guarded additive CDB publish (same job, unchanged writer).
- Evening reserve 200 → 15 (`PROPLINE_EVENING_RESERVE`), evening archive minimum 150 → 10: quota resets 00:00 UTC, nothing else runs between 22:00 and reset.
- Tests: 44 nightly + 37 evening tests pass. Rollback: revert PR.
