# Morning run stabilization after 29.11 outage (Codex patches 64-67)
- 64: point-model + SG shadow in a separate job after a successful offer deploy (offer-player history only; local peak 175 MiB); failures never touch the offer.
- 65: one shared rule (feed.py) keeps winner-less 7-day-void rows out of public results; replaces the four hotfix copies (#1911-#1914); void stays in the ledger.
- 66: pipeline memory -18 % on 107k-match fixture (2932 -> 2404 MiB), offer byte-identical.
- 67: pre-merge CI runs a short morning chain on fixtures (pipeline feed -> prepare_feed -> predeploy -> confirm).
Revert: revert this PR.
