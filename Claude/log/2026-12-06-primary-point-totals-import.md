# Primary TennisAPI point totals: exact private CDB intake

Pilot 47654629449 used 12 calls and verified 24 NULL-only point totals
from six ATP/WTA matches in a private immutable release. This importer
recognises the TennisAPI source explicitly. It does not relabel the batch
as Matchstat and it makes no provider calls.

It checks the release, exact batch SHA-256, one canonical year partition
SHA-256, exact unambiguous canonical/provider identity across CDB, only
the four positive-integer totals, and no existing values overwritten.
It uses the existing guarded staging, same-revision dry run, global writer
lock, immutable prewrite backup, manifest compare-and-swap, independent
readback and zero-change repeat check. No public artifacts for this route.
No production write or dispatch is authorized by this PR alone.
