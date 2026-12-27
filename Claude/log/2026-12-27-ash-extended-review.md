# API.SH extended history review

This opt-in path reads archived ATP histories and a pinned local CDB. It
prints aggregates and a deterministic digest of the proposed NULL additions.
It rejects output batches and run subsets. The existing production allowlist,
writer, workflows and default historical cutoff are unchanged.

## Reproduction for Claude

Use a private working directory outside the checkout. The input archive is
the 30 history page blobs under research/tennis-jobs/pages from tbt-data at
`d1ceffceb90c12799ca39d0e7882b08a16b3b7ae`. Use the full recursive Git tree
JSON from that commit and its actual root tree ID. The checks reconstruct
each Git directory on the path, validate every history blob, and check CDB
partition hashes, row counts and unique IDs. Supply the original history
release matching the pinned SHA below. No provider credentials are needed.

```sh
PYTHONPATH=api:scripts python scripts/apish_cdb_batch.py --extended-dry-run \
  --tree "$PRIVATE/tree.json" --pages "$PRIVATE/pages" --history "$PRIVATE/history" \
  --tree-sha b730987fbff01cbdc2b7d4b2e81cc4e3f13306a0 \
  --manifest-sha256 9ad8436526bc24fa27a011408d3f7ce490160e3533364f872fe8d1f975dc0658
```

## Evidence

297 responses contained 124,266 observations. The existing history linker
identified 28,851 distinct matches after 9,369 duplicate observations.
The extended review additionally requires exact day, event, round, surface,
complete score and compatible best-of, plus agreement of the original counts.
Only ATP labels verified in this archive are supported. Indoor hard is
compared at the hard surface level. Missing canonical best-of is allowed
only with a complete source score.

An independent local calculation joined raw histories by date and both
names, oriented both players by result and checked the winner and every
set. It recomputed all 492,748 original proposed cells without the box-score
normalizer, with no numerical differences above 1e-12 and no populated
targets. Two additional safeguards changed the recommendation.

- 57 matches (1,504 cells) conflict with existing service games won.
- 114 more matches (4,788 cells) lack a one-to-one source identity. Check
  source IDs across the entire archive and all competing CDB pairings,
  including those later excluded by other checks.

| Years | Matches | Direct counters | All NULL cells |
| --- | ---: | ---: | ---: |
| 2000–2014 | 1,011 | 14,154 | 46,482 |
| 2015–2020 | 9,603 | 115,236 | 403,196 |
| 2021–2026 | 1,069 | 10,422 | 36,778 |
| Total | 11,683 | 139,812 | 486,456 |

Direct counters count one representative per native metric. All cells include
mirrored return statistics, derived fractions and 4,044 legacy totals.
The independent check also passed for every retained cell. Expected SHA-256
of sorted match IDs and additions, one JSON pair per line, is
`a1e69c2d9fb64829fe1a878233a5cf9d51abaf035faed4f61303b9750d7fe502`.
In-memory replay found zero additional fields and zero overwrites.

255 local tests passed across API.SH, Sackmann, tennis jobs and Matchstat
batch contracts. No provider call, CDB publication or remote readback.
Do not treat this report as approval to import or evidence of predictive
gain. Revert this PR to remove the review command.

## Follow-up all-copies veto review

Independent synthetic regressions reproduce the defect where a conflicting
source copy is discarded before the score-pairing observation callback. The
extended review now associates all source IDs before CDB pairing, checks
normalized completed final games and merges optional tiebreak evidence,
checks explicit winner/tour/best-of and compatible hard-surface labels, and
compares original typed counters in a stable two-player orientation. Missing
or incompatible evidence cannot silently confirm a usable copy.

The original extended-dry-run CLI still cannot emit a write batch. Exact-head
isolated tests passed: 74 targeted tests and 4 subtests; 199 tests and 4
subtests in the expanded offline suite. Two new end-to-end synthetic
regressions failed on the prior head. The existing report above describes the
prior revision, and must not be used as approval of a revised proposal. Re-run
on a current coherent canonical snapshot and independently confirm the exact
retained field count and proposal digest before any staged write.

## Separate guarded extension prototype (not production-enabled)

The legacy APISH/Matchstat batch schema remains unchanged. The separate
`apish_extended_history_v1` adapter accepts only the 66 typed box-score fields
(48 counts, 18 rates) and requires an exact revised review digest, positive
approved counts, verified source/tree and both canonical manifest pins.
Its explicit CLI modes only create a private stage or rehearse on a new local
copy. Local proof requires exact NULL-only mutation, full partition readback
and source replay-zero. A successful rehearsal can emit exact private stage,
receipt and SHA256SUMS evidence for immutable review.

The default-off guarded executor is a transport contract, not a new remote
credential, workflow or dispatch path. A separately reviewed existing
transport must independently verify a successful same-revision immutable
dry-run receipt, own the global writer lock, obtain coherent CDB bytes, re-run
and match the entire approved stage, preserve an immutable physical backup
and read it back, verify the live manifest CAS, publish only the exact affected
partitions and manifest, independently download persisted bytes, compare all
rows and repeat the source review to zero. A partial/failed publication retains
the owned lock. The old writer allowlist is not broadened. Local synthetic
fixture transports exercised success, default-off, invalid proof, changed
source/target/typed fields, NULL-only, corrupted backup, CAS and partial
publication; no actual remote transport is enabled or exercised.

216 offline tests and 4 subtests passed on the isolated follow-up with the
existing relevant API.SH, writer and typed-score tests. No provider traffic,
private data access, real canonical mutation or workflow dispatch.
