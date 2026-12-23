# 2026-12-22: shorter prediction refresh

**Why (owner):** a refresh takes about 38 minutes and holds the CDB lock. Two parts repeat work without a result.
**Change:**
- Comparator: it only uses matches before UTC midnight, yet every refresh replayed about 985,000 of them (124 to 143 s) and uploaded about 115 MB again. A refresh now keeps the published one when its checksum, champion and cutoff day match. Otherwise it is built as before. The independent read-back before deploy is unchanged.
- Frozen 7.2.1 research capture: its ledger belongs to an earlier champion, so each run scored for 83 to 97 s and then rejected the result. The same check now runs first.
**Not changed:** the challenger comparison. The morning run skips it to save memory, so moving it to the morning would have switched it off. Model, pick rules, CDB writes and the first refresh of a day stay the same.
**Effect:** results added to the CDB for past days during the day reach the comparator the next morning.
**Evidence:** offline tests and the live index header read correctly (champion, cutoff 2026-12-22). Real saving to be read from the next refresh. **Rollback:** revert the PR.
