# C-041: switch the bulk import to the private archive

- Archive readback: [47524903304 / 145689167610](https://github.com/BackstageTalks/tbt/actions/runs/47524903304/job/145689167610) verified identical ZIP and sums. The importer resolves the pinned private draft by numeric release ID and binds both assets by numeric ID. No release-list or public artifact fallback.
- The downloader verifies private repository identity, release identity, asset sizes, full checksum manifest and pinned ZIP SHA-256 before atomic local extraction. No signed URLs, ZIP contents, or odds are emitted; no new provider calls or artifact uploads.
- PR validation is dry-run only and fails if staging returns any new rows, fields or years. The existing guarded main/write request, writer lock, CAS and backup are unchanged; this PR does not change the request file. Actual private input dry-run remains to be verified in GitHub Actions.
- Test evidence: 65 local tests passed (download, archive, writer lock and workflow coverage); all HTTP and ZIP exercises use synthetic inputs.
- Before any deletion, require an approved merge and a green private-source zero-delta dry-run on main. If source verification fails, pause imports or restore the same verified private source configuration; do not restore a public artifact or relax the digest requirement. No deletion by this PR.
