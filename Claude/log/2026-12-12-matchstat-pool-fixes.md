# Matchstat player pool fixes (Codex review on #2253)

- Pool keyed by (tour, id): same numeric id on ATP and WTA no longer drops one player.
- Pool built from captured raw of any season (ids stable), so a new season does not end with 0 candidates.
- Test added; 18 pass. Rollback: revert PR.
