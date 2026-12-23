# 2026-12-22: weekly ranks read the main ranking list

**Why:** trial run 51195033623 got both lists of 21 December, but each ended at exactly 900 players. The size check refused them and nothing was stored.
**Change:** the collector reads the main list (`/{tour}/ranking/singles`), which says itself whether another page follows, and falls back to the dated route. A refused list now reports page sizes and rank ranges.
**Unchanged:** model, CDB, offer, paid APIs. **Evidence:** offline tests. **Rollback:** revert the PR.
