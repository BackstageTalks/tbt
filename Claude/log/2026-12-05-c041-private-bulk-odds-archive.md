# C-041: archive the original bulk odds ZIP in a private draft

- Manual main-only runner workflow. The source artifact metadata of run
  45135311353 identifies artifact 14800780568, 16,740,941 bytes, SHA-256
  a7e4b47231f25adb5cd55d0bb62047cfde0c952c0671bbc65c6a49018e2966b0.
  It is read through the Actions API with an Actions-read runner token.
- Only the exact private tbt-data repository is eligible. The backup remains
  an unpublished draft prerelease with the fixed version tag. The original
  ZIP and SHA256SUMS are read independently by private asset ID. A retry
  may fill a missing verified asset but never replaces one; any mismatch,
  unexpected release state, changed inventory, or public visibility fails.
- No paid API, CDB/model changes, public workflow artifacts, content logging,
  release publication, or deletion of the public copy. The importer stays on
  its existing source until an authorized runner verifies the private copy.
- Verification: 34 local pytest checks (archive, public-artifact guard, workflow
  security audit) passed. Synthetic GitHub API tests exercise digest, source identity,
  private-only destination, credential-free redirects, draft state, independent
  readback, retries and the main-only workflow. No real transfer or dispatch
  was performed by this change.
- Rollback: disable the migration workflow if needed. Leave both the original
  source and any private draft intact; do not broaden access or restore any
  public upload. Consumer cutover and verified cleanup are separate steps.

- C-042 hosted CI on code head `905ddf1d6fd9dce17cc989e6536f60f451bf089f`: [run 47515044832](https://github.com/BackstageTalks/tbt/actions/runs/47515044832) passed the full backend pytest and real-browser checks. This entry is documentation-only; exact-head checks remain required after the note update.
