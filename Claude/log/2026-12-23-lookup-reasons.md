# 2026-12-23: why the morning lookup leaves picks without a result

**Why:** the first real run (51236499523) asked about 200 events; 126 stayed without a result under one label.
Read-only check of the ledger against the CDB of 23 December, 90 still pending issued events (82 + 8 TOP/VALUE):
- 65: the pair has no result, and one or both players met another opponent in the same tournament
  around the same time. The listed match was most likely never played.
- 20: played and stored, but the provider has no ace statistics (most of them) or a usable score.
- 5: no evidence either way.
All background events were not sampled. About 350 of them are from 21 to 24 November, the lost CDB days in #2612.

**Change**
- The run prints `why_unresolved`, split into issued picks and background: provider status, HTTP code, other pair,
  missing score or statistics. Labels only, no names or payload.
- An event the provider lists as cancelled, with the same ID and the same two players, is VOID after 72 hours
  with reason `cancelled`. A stored final result wins, and a later real result replaces the VOID.
- Public Results keep such a pick as VOID; feed validation used to require a winner for every result.
- Everything else stays pending. `AUTO_VOID` for failed lookups is still off (#2545).

**Not done:** a player's other match is not used as proof for VOID. The provider's real answers come first.
**Unchanged:** model, picks, odds, provider calls, CDB. **Evidence:** offline tests; provider answers not seen yet.
**Rollback:** revert; voided picks keep their record in the ledger.
