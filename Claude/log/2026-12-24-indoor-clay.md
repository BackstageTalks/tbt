# Indoor clay stays clay

- Change: `normalize_surface` returns clay for "Red clay indoor", "Indoor clay" and "Clay - I"; the hall is set separately in `indoor`. "Hard - I" is now indoor hard.
- Why: every surface text with the word indoor became indoor hard, so the model used hard-court form for a clay match.
- Change: a proven clay hall travels as an optional `indoor` flag through the bracket contexts, the comparator, its cache key and the saved forecast context. Other surfaces and unmarked courts keep their exact previous shape.
- Change: the comparator reads one authorized snapshot per request; the hall for the model comes from the same checked fixture as the card (players, tour, future start, status). For clay the parser and the brackets share one consensus of all flags and court texts of the event and its tournament: agreement gives indoor or outdoor, a contradiction stays unknown.
- Change: a hall is never inherited from another match of the edition; before the model it is weighed again from the match's own event and feed rows.
- Evidence: 487 CDB matches of 24 December carry the provider text "Red clay indoor" and the surface indoor hard. 1,448 related tests pass.
- Not changed: "Carpet indoor" stays indoor hard (590 matches), and an unmarked court stays unknown, not outdoor.
- Known limit: an analysis opened by hand knows the hall only when the match is in the member's offer. A bracket match outside the offer, or players picked by hand, is computed as unmarked clay.
- Risk: low; only new or refreshed indoor clay matches change. The stored 487 rows need a separate approved correction.
- Rollback: revert this commit.
