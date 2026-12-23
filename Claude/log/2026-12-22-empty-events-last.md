# 2026-12-22: statistics queue asks last for events the provider does not cover

**Why:** run 51156995663 spent 1,459 of 2,000 calls on empty answers. All 1,185 Challenger matches of April and May 2022 were empty, and 45 to 59 % of ITF qualifying.
**Finding:** coverage is decided per event day. In stored ITF qualifying 91 % of event days were either complete or completely empty.
**Change:** two empty answers without a hit move the rest of that event day to the end of the automatic queue; three do the same for the event and forty for a level in one month. Answers already stored in the CDB count. Matches younger than seven days are never deferred. At night new calendar days come before deferred matches.
**Nothing is dropped:** a deferred match gets no marker and is asked when the queue has nothing better.
**Evidence:** replay of stored answers of 2022, 2023, 2024 and 2026 with this code, newest first: 21 to 33 % fewer calls before the deferred part, 99.6 to 99.9 % of the available statistics found, empty answers down from 25-39 % to 6-9 %. The live order differs. No provider calls or CDB writes.
**Unchanged:** quotas, crons, retry periods, model, offer. **Rollback:** revert the PR.
