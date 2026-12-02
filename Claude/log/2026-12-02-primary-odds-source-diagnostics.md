# #2022: split primary Match Winner source diagnostics

- Report one-sided provenance as `source_missing_one_side` and two different supplied origins as `source_conflict`. Pair admission and existing source comparison are unchanged.
- Test native and legacy envelopes, the documented winner market key, aggregate counts, no new fetches, and the absence of raw source values in public diagnostics.
- Existing historical reports did not retain per-choice source values or enough data to distinguish a missing winner market from an alternate key. No historical counts are imputed.
