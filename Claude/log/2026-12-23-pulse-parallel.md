# 2026-12-23: Pulse results and prices run side by side

**Change:** the two feeds of `pulse-results.yml` have separate concurrency groups and state files (`pulse-results`, `pulse-prices`). Each run subtracts the calls of the other feed and of the Slovak offer from the plan.
**Why:** reading the 30-day results of the remaining bookmakers takes up to 4.7 hours at one call a minute and would hold up the half-hourly prices.
**Known effect:** the first price run stores every match once, because its new state is empty. Both feeds reading the same bookmaker in one minute can meet the minute limit; the collector then waits and tries once more.
**Not changed:** CDB, model, picks, web, crons. **Tests:** `tests/test_pulse_results.py`. **Rollback:** revert.
