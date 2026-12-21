# SG daily read-back (#2408)

The existing morning health check reports aggregate persisted sets and games
captures for the seven completed Bratislava days. Only market freezes before
scheduled start count. A missing blob or malformed evidence is unavailable.
No additional reads, provider calls, writes or changes to the prediction path.

Local check on 3932f7cf plus this diff passed 23 tests in tests/test_health_morning.py.
Production counts remain unverified pending a natural health run.
Risk is an unavailable report for malformed historical rows. Zero captures can
reflect no eligible lines. Revert this PR to restore the prior recency check.
