# Sackmann season backfill (#2169)

- Replace the combined-year dispatch with 22 ordered ATP/WTA waves on the existing guarded workflow. Preserve the pinned archive, score rules, canonical-ID holds, NULL-only write / CAS and App credentials.
- Reuse independent match-history evidence across both tours: two tournaments and two distinct opponents, one-to-one IDs, and exclude the target match. Adjacent-year evidence cannot stage values. Wikidata is corroboration only.
- Verify exact predecessor, checksum, original Actions attempt and ancestor SHA. A fixed immutable completion proof prevents repeat dispatches from writing again; check it while holding the existing writer lock. Enforce the strict <3% major-conflict gate in the publisher too.
- 83 local targeted tests passed and cover identity, ordering, proofs, the publisher gate and writer contract. ATP 2025 current-snapshot dry-run and hosted CI are release gates; report aggregate results in #2169. No production dispatch or writes performed by this PR work.
- Risk: fewer eligible fixtures if identity evidence is incomplete; fail closed. Rollback before merge: leave the draft unmerged. After merge: revert this PR; do not revert canonical data by reverting workflow code.
