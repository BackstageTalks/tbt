# 2026-12-19: Slovak prices for every specialist from one request

**Change:** `pulse-sk-offer.yml` already receives all markets of a match. It now also stores open aces, double faults, sets, games and winner prices of upcoming singles as separate sections in private tbt-data (`research/tennis-jobs/pages/*-pulse-sk.json.gz`). No extra provider call; the model still reads only the aces offer. A failed archive does not affect that offer.
**Admin:** PulseScore has its own API card: 500 free calls a month, our own count (the provider does not report a monthly balance), reset on the 1st and the 24-hour quality.
**Evidence:** tests and the stored real response of 19 December. **Rollback:** revert PR.
