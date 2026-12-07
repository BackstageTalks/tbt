# C-054: Sackmann season scopes 2016–2026 through the guarded import

- Pilot waves wrote 607,030 verified values (runs 47759844082, 47774341255). The stage script already supports year scopes (ATP main/qual_chall/futures + WTA main/qual_itf) with the same identity, quarantine and 3 % gate; the workflow only exposed the two pilot scopes.
- Change: workflow accepts scopes 2026…2016. A season write needs its own exact dry-run receipt/reviewed SHA plus the verified live-readback proof of the previous wave (pilot-expanded or an earlier season) from the same or an ancestor revision, with repeat 0.
- Tests: test_cdb_writer_workflow_coverage 4 passed; YAML parses; Sackmann stage suite unchanged (one pre-existing failure identical on main).
- Rollback: revert; pilot scopes behave as before.
