# 2026-12-20: PulseScore stops on a rate limit and marks partial coverage

**Change:** after HTTP 429 the collector sends nothing more in that run. Bookmakers it did not read keep their last prices under their own capture time, and a run without any answer leaves the stored offer untouched. The report names partial, skipped and capped books.
**Unchanged:** one key, 12 calls per run, 480 a month, 8 hours of validity, all markets. Taken from the draft #2472 without its switching between keys.
**Evidence:** offline tests. **Rollback:** revert PR.
