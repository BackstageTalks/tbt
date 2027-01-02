# Six exact CDB candidate freshness review (read only)

- Reason: the pinned December 28 snapshot is no longer current, and only six
  source-candidate Challenger events (four TML 2021, two TennisStats 2022)
  warrant an immediate, tightly scoped readback. No identities or raw source
  rows are added to the repository.
- The one-time manual workflow requires the exact reviewed main SHA, explicit
  owner approval, default-OFF opt-in variable and SHA-256 of an exact separately approved six-row
  private immutable release `blinq-cdb-exact-candidates-20270102-v1` in
  `BackstageTalks/tbt-data`; the audit cannot create this release. It mints the same contents:read
  App token as the existing core census, uses the verified stable CDB snapshot
  downloader and global identity checks, and emits aggregate counts only.
  No API keys, data requests, writes, publication, model or scheduler changes.
- Reuses the existing typed count/ratio registry, NULL-only comparison,
  canonical tier classifier, full set-tape verification and quality-ready
  measurement. Existing provider conflict markers, score absence, context drift
  and populated conflicts hold the entire candidate. Every output remains
  review-only; source-country/ATP crosswalk and provenance need separate
  independent verification before a future exact write approval.
- Local read-only in-memory checks (against available checkout): positive
  immutable review, idempotent comparison, existing-value conflict, seven
  hold conditions and manifest hash/duplicate/scope/invalid counts passed.
  CI on exact PR head pending. Actual current snapshot not accessed.
- Risk: strictly read-only snapshot may contend for GitHub bandwidth; run once
  after the owner's explicit approval and no active canonical writer race,
  and disable the opt-in afterwards. Rollback: revert these new files.
