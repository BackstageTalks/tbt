# Manual API.SH: select one account and request ceiling

In **Actions → BlinQ API.SH · ručný zber → Run workflow**, select a configured API.SH account and enter a ceiling from 1 to 30. The default is 30. `ash:main` is ATP history, `ash:B` WTA history; the other keys retain their configured uses. Keep **check_only** on to see the effective ceiling with zero provider calls.

Collection uses the lower of the chosen ceiling and available daily/rolling quota. Existing claims, account cooldowns, nightly schedules and key routing are unchanged. Responses go only to the existing private provider archive. This workflow does not import into CDB, and does not change the existing scheduled or guarded import paths.
