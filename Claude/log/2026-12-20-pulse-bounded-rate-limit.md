# PulseScore: stop on a rate limit and mark partial coverage

- Stop the entire collection on a transient/ambiguous 429 (including Retry-After) without switching credentials. A clear monthly quota rejection can advance only as in the draft; if the last alias is rate-limited the run ends. Every attempt still counts toward the 12/run and 480/month limits.
- Distinguish skipped books, capped pages and partial runs in coverage. Keep still-fresh rows from untouched books only with their original per-event timestamp, and archive newly captured rows only. A total failure leaves the last offer unchanged.
- Offline verification on PR #2472 base bb279d3: 16 tests passed across test_pulse_key_failover.py and test_pulse_sk_offer.py. No credential, provider, CDB or deployment test was performed.
- Review preparation incorporates main `81a01dc`: retains the expanded markets and the authorized 8-hour window; retained rows expire from their own original timestamps rather than the newest partial capture.
- Risk: a transient throttle may leave fewer fresh quotes; do not extend their freshness or bypass the limit. Roll back by reverting this commit on the draft branch.
