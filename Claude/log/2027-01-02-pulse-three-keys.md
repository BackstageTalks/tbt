# 2 January 2027: one Pulse key per bookmaker and an hourly offer refresh for tennis

**Change (owner, 2 January):** Tipsport reads with `PULSE_TS`, Fortuna with `PULSE_K`, Niké with `PULSE_L`, 500 calls a month each. Every read names its key before the call; a missing or refused key skips its bookmaker and is never replaced by another key. `PULSE_PRO` is no longer used by this job. Setting `BLINQ_PULSE_FREE_KEYS=false` returns to it.
**Rhythm:** as in table tennis, hourly at five past: Niké 08-18, Fortuna 10-20, Tipsport 12-22 Bratislava time, one page each, and the existing append-only offer refresh starts right after the read. The full morning read stays with the external cron. At most 16 calls a day and key (4 + 11 + 1), 496 in 31 days; daytime reads stop when only the coming mornings are left.
**Limit:** the windows are 11 hours, not the 15 of table tennis, because tennis also needs the full morning read. GitHub may start a scheduled run late. A refresh took 137 API requests on 2 January; a running refresh is never doubled.
**Tests:** `tests/test_pulse_free_keys.py`, `tests/test_pulse_key_failover.py`. **Rollback:** the variable above or revert.
