# 2 January 2027: the former common Pulse key now belongs to Tipsport

**Why:** the live read after #2866 reported Tipsport as `duplicate_key`: the owner's secret `PULSE` holds the same key as `PULSE_PRO`, which the separate-key mode no longer reads.
**Change:** only keys of two bookmakers are compared for duplicates. When a bookmaker owns the former common key, its calls already made this month count against its 500.
**Tests:** `tests/test_pulse_free_keys.py`. **Rollback:** revert.
