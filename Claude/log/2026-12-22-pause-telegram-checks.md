# 2026-12-22: Telegram checks paused

**Why (owner):** the Telegram offer cron is off because members use the app. Without new sends the ten-minute result check (about 140 runs a day) and the daily Telegram/web comparison have nothing to do.
**Change:** both start only when the repository variable `BLINQ_TELEGRAM_ACTIVE` is `true`. Manual runs still work. No code or ledger removed.
**Checked:** the last result run reported `no_unreported_issued_day` and `results_delivery_disabled`, so no report is lost.
**Open:** single results missing on the web for 16 and 18 December stay a separate task.
**To resume:** set the variable to `true` and enable the cron "BlinQ TG". **Rollback:** revert the PR.
