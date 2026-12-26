# History merge memory optimization (#2689)

**Change:** Use scalar singleton indices, promote repeated keys to ordered lists, partition fallback signature buckets by UTC year, and preserve canonical identity disambiguation and deterministic output. No change to match identity semantics, model, KPI, source data or writer protections.

**Evidence:** Two exact reviewed code/test blobs preserved at `4c142febc61c865464aecdacace3cdd42c2aaffb`; full CI 51914719308 passed. Exact-dependency synthetic benchmark matched every output storage dictionary for 200,010 inputs, with 41 adversarial permutations passing; measured indexing work peak 84.60 to 24.37 MiB, not real pipeline RSS. New head CI and exact Codex review pending. Actual next natural morning run must achieve target peak and zero memory skips, with timely publication.

**Risk:** Identity multiplicity or order could change if singleton promotion or UTC partitions mishandle collision cases; regression tests cover repeated aliases, cross-year boundaries and ambiguous triples. No canonical write in testing.

**Rollback:** Revert exact squash merge if equivalence or real acceptance fails; keep previous pipeline guard and no data rollback unless independently verified necessary.
