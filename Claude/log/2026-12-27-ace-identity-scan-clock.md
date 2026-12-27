# ACES bookmaker identity and status observations

Match Betr separately from BetRivers and defer a kickoff observed during the current scan until a later snapshot. Preserve conflicts and reject timestamps beyond the response clock.

Tests passed for 36 offline cases covering the price gate, receipt timing, contradictory evidence and storage.
Risk includes delayed confirmation by one poll and changes to which verified ACES quotes count. No history is rewritten.
Rollback by reverting this commit and checking the next normal status snapshot and ACES price classification.
