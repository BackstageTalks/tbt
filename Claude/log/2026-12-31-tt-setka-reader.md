# Accept Setka Cup in the TT reader

- **Change** The TT board accepts Setka Cup. Detail selection and notification deduplication distinguish its fixtures from other competitions with identical start times and player labels. Existing notification keys remain unchanged. This reader does not activate a feed.
- **Test evidence** 61 focused Python tests passed, including validation, results and duplicate notices. JavaScript syntax and offline Chromium checks passed. Synthetic before and after screenshots for both routes at 390 and 1440 px are in docs/review/tt-setka-key.
- **Risk** Reverting while published Setka rows remain in current or historical boards would reject those boards. The private model study does not need this reader.
- **Rollback** Keep publishing disabled for Setka. Verify that no current or retained public board includes Setka before reverting this PR. Preserve issued records.
