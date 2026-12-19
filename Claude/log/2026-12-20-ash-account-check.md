# 2026-12-20: free credit check for API.SH accounts

**Why:** accounts B, BT and D answer HTTP 402 to their first call while main works, and a topped-up key would still wait a week.
**Change:** `tennis-nightly.yml` with `check_only` prints credit numbers and flags per API.SH account from the free account request (no identity, no credits spent). The weekly pause after 402 ends as soon as that request shows credit.
**Evidence:** offline tests. Limits and keys are unchanged. **Rollback:** revert PR.
