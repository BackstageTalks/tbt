# Prevent a rescheduled legacy pick from rolling into a new daily offer

- The final offer attributes an already issued legacy contract to the betting day of its frozen issuance start, not a rescheduled fixture. The Telegram daily lock uses the same immutable date where known.
- Incident shape: a legacy ACE contract had no explicit betting day. Its frozen start and new fixture start fell into distinct Bratislava betting days. The moved card incorrectly reached strict verification on the new day.
- Regression tests cover the cross-day rollover across the 06:00 boundary, unchanged ledger and feed, correct final certificate, and a same-day schedule disagreement still failing the guard.
- Risk is limited to final-offer inclusion and daily lock attribution for prior issuance. No ledger rewrite, source calls, or change to the publication/start checks. Roll back by reverting this commit.
