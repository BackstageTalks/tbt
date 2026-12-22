# 2026-12-22: PulseScore results archive collector

**Change:** `scripts/pulse_results.py` and the manual workflow `pulse-results.yml` read finished tennis matches (the provider keeps them 30 days) or upcoming prices of eight foreign bookmakers. Unchanged rows go to private `tbt-data` under `research/tennis-jobs/pulse-results/` and `pulse-events/`. The public log shows counts and field names only.
**Why:** ITF is the largest hole in the CDB: all fields are present in 40.5 % of ITF-M and 44.3 % of ITF-W matches of 2026 (coverage run 51112869766). Whether PulseScore fills it is unknown until a one-page probe shows the tennis fields.
**Limits:** one call a minute per bookmaker, 8,000 calls a month, never past the shared 30,000 together with the offer count, 300 pages per bookmaker and run, stop after 320 minutes or at the end of the UTC month. Niké, Tipsport and Fortuna are excluded so the offer and TTBT keep their minute.
**Not changed:** CDB, model, picks, web, existing collectors. A CDB import needs its own reviewed step.
**Tests:** `tests/test_pulse_results.py`, no provider call. **Risk:** spends paid Pulse calls only when dispatched. **Rollback:** revert.
**Guard changed:** `tests/test_pulse_sk_offer.py` allowed the paid key in one workflow only; it now names exactly two, `pulse-sk-offer.yml` and `pulse-results.yml`.
