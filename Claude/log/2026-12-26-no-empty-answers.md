# API PRO fill: one hit no longer opens thousands of known-empty matches

- Finding (Codex, confirmed in runs 51868368537, 51875022119 and 51881531707): all 6,472 remaining statistics candidates belong to events whose earlier answers were empty. The night run therefore spent 450 calls on 80 days of history and stored 11,974 new matches.
- The sample of known-empty matches (20 a run) was taken from the front of the queue, and a single hit released all the others. Now the sample is spread over different events, a hit opens only its own event and year, and three empty answers in a row close that event again. The sample ends after 20 empty answers in a row.
- New matches are asked before every known-empty one, as before, so the 11,974 new ones come first.
- No provider call was made. Caps, reserves, schedules, the writer lock and NULL-only writes are unchanged.

## Tests

- New tests: a hit among 100 events opens one of them, another year of the same event stays closed, new matches go first. The old expectation "one hit continues with everything" is replaced. Full pytest passes locally.

## Risk

- Statistics that the provider adds later to an old event are found more slowly: that event is sampled in turn instead of being read at once after an unrelated hit.

## Rollback

- Revert this commit. No stored data or marker format changes.
