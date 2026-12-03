# Fortuna capture detail cap and bounded runtime

- Increase the shared strict detail cap to 200. The workflow inherits the CLI default; exceeding coverage remains fail-closed. Preserve catalog and per-request pacing, limit same-day/default capture to 300 seconds, and allow at most 600 seconds for next-day capture with a 14-minute outer job, versus 8 minutes for same-day. Keep existing clocks and quote, CDB, paid-API and publication gates.
- Stop on top-level navigation HTTP 403 or 429 without continuing or retrying. Do not start another detail after pacing crosses the deadline. Counts distinguish cap omissions from details left unopened when collection stops.
- Offline: 89 tests and 144 subtests passed across capture, workflow, archive, consumer and freeze. Synthetic inventories of 125 and 200 fit; 201 is incomplete. No live Fortuna request, deployment or write to CDB.
- Risk: browser downtime, rate limits, source errors or the remaining time/size limits can still prevent complete coverage; 200 is a ceiling, not a guarantee of prices. Revert this commit to restore the prior limits and telemetry.
