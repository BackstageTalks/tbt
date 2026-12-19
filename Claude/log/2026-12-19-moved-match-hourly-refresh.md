# 2026-12-19: hourly refresh no longer stops on a match moved past 06:00

**Observed:** data.yml current-refresh failed hourly from 07:15 UTC with "aces website/confirmed=6 reserved/sent=5". An ace pick issued on 18 December for a 05:00 match (event 17729228) was rescheduled to 07:00, so its betting day became 19 December after that day's offer was confirmed.
**Change:** after the daily offer is confirmed, a TOP/VALUE/ace pick issued for another day is not added to it. Picks that the confirmed offer itself contains stay. Selection rules, the morning build, PRIME and settlement are unchanged.
**Evidence:** replay on the real ledger, feed and Telegram receipt of 19 December: before 6 vs 5 (same error), after verified with 5. Test in test_r55_daily_offer_snapshot.py. **Rollback:** revert PR.
