# Indoor clay stays clay

- Change: `normalize_surface` returns clay for "Red clay indoor", "Indoor clay" and "Clay - I"; the hall is set separately in `indoor`. "Hard - I" is now indoor hard.
- Why: every surface text with the word indoor became indoor hard, so the model used hard-court form for a clay match.
- Evidence: 487 CDB matches of 24 December carry the provider text "Red clay indoor" and the surface indoor hard. 1,086 related tests pass.
- Not changed: "Carpet indoor" stays indoor hard (590 matches), and an unmarked court stays unknown, not outdoor.
- Risk: low; only new or refreshed indoor clay matches change. The stored 487 rows need a separate approved correction.
- Rollback: revert this commit.
