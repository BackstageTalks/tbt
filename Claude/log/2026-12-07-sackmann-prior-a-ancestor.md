# C-053: Sackmann wave B may use a wave-A proof from an ancestor main revision

- Evidence: wave A wrote 206,496 values (run 47759844082, readback, repeat 0) on 5286f6b. Main then moved to 26ac088 (#2181), so the wave A/B/C write (run 47764486809) failed `REVIEWED_SHA == GITHUB_SHA` and a wave-A re-run on the new main has 0 values to stage.
- Change: the prior-A proof is still verified (immutable release, checksums, scope, repeat 0, second run 0) but its `workflow_sha` must now be the current revision or a strict ancestor (GitHub compare status identical/ahead) instead of identical. The dry-run receipt and reviewed SHA for wave B itself remain exact.
- Tests: tests/test_cdb_writer_workflow_coverage.py 4 passed; YAML parses. `test_rehearsal_preserves_full_manifest...` fails identically on main (pre-existing).
- Rollback: revert this commit.
