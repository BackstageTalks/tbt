# 2026-12-28: reviewed batch of fourteen Codex drafts and one fix

**Included:** #2755, #2756, #2757 with #2772, #2758, #2759, #2760, #2761, #2762, #2763, #2765, #2766, #2767, #2768, #2771.
**Everything new is off by default.** Nothing in this batch is switched on: no repository variable, secret, schedule, provider call or database write.
**Fixed while combining:**
- ACCA (#2768) would have accepted the bookmaker median of #2772 as a real book. No bookmaker sells such a ticket, so a median can no longer be a leg.
- The public auth configuration carries `pwa_stats_enabled` only while that feature is on.
- The ACCA tab name stands after the existing tabs.
- Seven tests did not know the new helpers. Codex had skipped the checks, so nobody saw them fail.
- The stylesheet additions were joined from the exact blocks of every draft.
**Risk:** low while off. Each feature still needs its own measured approval before it is switched on.
**Rollback:** revert this merge.
