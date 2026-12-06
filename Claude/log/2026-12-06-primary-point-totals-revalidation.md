# Primary TennisAPI point-totals revalidation

The first guarded import in #2165 used 84 tests and 4 subtests on its rehearsal (run 47660379764). Live run 47662235499 independently confirmed 24 additions in six matches, no overwritten value, and zero delta on repeat. No provider calls were made by either import.

The follow-up pilot staged 60 values; dry-run 47666373018 stopped after an unrelated writer advanced the partition. Allow an explicit recovery only with byte-exact original partition evidence from a private immutable release and an exact new partition SHA. Require complete equality of every selected canonical row, then the existing identity, NULL-only, count conservation, backup, writer lock, same-revision dry run and publication CAS. The dry-run receipt matches the explicit new SHA. Future collector releases may carry the exact original partition directly; older batches can use a separate exact recovery asset. The first legacy baseline was reconstructed byte-for-byte on the pinned library versions and verified by independent private download. Widen the writer batch bound to 96 rows without increasing API spending here.

Tests: existing strict-pin and schema checks, synthetic Parquet equality under unrelated drift, changed/missing/duplicate target rejection, and refusal when either pin mismatches. No workflow dispatch, provider calls or production data writes by this code change.

Risk: byte-exact original partition may be unavailable, or legitimate changes to a selected row may prevent recovery. Both are fail-closed. Roll back via a reviewed revert or omit the option; default remains the exact original pin behavior. Data already written requires the separately verified, batch-scoped rollback under the shared writer, not a code revert.
