# 2026-12-22: morning lookup of missing results runs again, automatic VOID off

**Why:** the targeted lookup of issued picks older than 36 hours (#2099) was skipped in all five
morning runs checked from 20 to 22 December. Its gate allows a 10 GiB peak, but loading the history alone peaks at
11.5 to 12 GiB. Daytime runs retry old days only for aces and double faults (#2071, #2092).

**Change**
- The lookup now needs 1.5 GiB of free memory, like the other light morning steps. With less it is skipped and
  the offer continues. The ACES/DF index over the whole history keeps the old peak limit, so it stays skipped
  in the morning; daytime runs do that work.
- At most about 180 seconds, besides the existing 200 events and the shared budget. The limit is checked before
  every call. Each call gets one attempt, so no retry wait can hold the offer. HTTP 429 ends the lookup for the day.
- TOP and VALUE winners still go first, then other issued picks. Each group starts at
  another event every day, so events without a result cannot take the same places every morning.
- Automatic VOID is off (`AUTO_VOID`). It needed one failed lookup after 72 hours; the owner wants repeated
  checks first (#2545). The run prints how many lookups failed.

**Unchanged:** model, picks, odds, KPI rules, identity checks, provider limits, CDB.
**Evidence:** offline tests only. Free memory at this step is not measured; later steps had 1.8 to 2.2 GiB.
**Check after the next morning run:** `morning_memory_headroom`, `settlement_targeted_backfill`, `settlement_safeguard`.
**Risk:** the morning run can take about 3 minutes longer. **Rollback:** revert.
