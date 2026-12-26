# Web accepts the boards from HBT2 and TTBT2

- What: the table tennis and handball board endpoints accept `display.yml` on `main` of the new public repositories `BackstageTalks/TTBT2` (1513029311) and `BackstageTalks/HBT2` (1513028887), next to the present `TTBT` and `hbt`. Repository ID and name must match as a pair. Signature, audience, branch and event checks are unchanged.
- Why: code and Actions move to public repositories, data stays private.
- Tests: `tests/test_board_publishers.py` with signed tokens (right source, wrong branch, workflow, event, spelling, mixed pairs, other sport, foreign key, audience, issuer, expired) and the full suite.
- Risk: low. Nothing changes until a new repository really sends a board; both have their switch off. While both sources are accepted, old and new workflows must not run together, because the later board wins.
- Rollback: revert this commit; the old repositories keep publishing. Follow-up: remove the two old pairs after the switch is proved.
