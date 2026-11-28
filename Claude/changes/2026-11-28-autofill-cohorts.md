# Hourly autofill: historical cohorts (Codex patch 49)
After primary targets, autofill pilots historical cohorts (≤100 calls); continues at ≥3 values/call; <1/call or >50 % empty/conflict -> 7-day cooldown; exhausted cohorts skipped. BP batches ≤500 per hourly run. Proven identity mismatches quarantined. Cohort state in Admin → Prevádzkový stav. Limits unchanged (5000/run, reserve 500, 14500/day, 17:07 UTC cutoff, morning protection, writer lock, read-back).
Revert: revert this PR.
