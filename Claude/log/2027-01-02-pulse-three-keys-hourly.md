# One Pulse key per Slovak bookmaker, hourly daytime reads (still off)

- **Why:** owner's request of 2 January: read regularly during the day, as in TT, so picks can be added. He arranges the keys with Pulse.
- **Evidence:** in the stored reads Tipsport had ace lines only for matches starting within about 6 hours (1 and 2 January), pages are ordered by start, so the first page is enough by day. Niké and Fortuna had none yet.
- **Change:** the separate-key mode accepts all three bookmakers and `book=first` (one call per key). A daytime read stops when its key has only the coming mornings left (4 calls each). In this mode the GitHub schedule is skipped; the external cron owns the time.
- **Budget:** 500 calls a month per key = 4 in the morning and 12 hourly reads a day (496 in 31 days).
- **Switch:** `BLINQ_PULSE_FREE_KEYS=true`, default off; `PULSE_TENNIS_BOOKS=tipsport,fortuna-sk,nike-sk`. Today's collection on PULSE_PRO is unchanged while it is off.
- **Limit:** a new line reaches the web only with the next offer refresh.
- **Rollback:** unset the variable or revert; no history is rewritten.
