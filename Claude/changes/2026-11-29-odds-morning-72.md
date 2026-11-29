# Odds source policy + morning resilience (Codex 72, on top of #1915 + #1916)
- Match Winner: primary TennisAPI first; PropLine median fallback controlled by BLINQ_PROPLINE_WINNER_FALLBACK (default true). Set false once primary prices >=80 % of matches 3 mornings in a row; then a match without a primary price has no odds (not TOP).
- Winner prices fetched max 15 min before publication; stale (>3 h) refreshed or removed; issued prices never change.
- Retry/backoff for transient git/provider errors, result-row quarantine, 06:50 watchdog + 07:30 check, Telegram admin alerts (primary <20 %, PropLine >80 %, 0 TOP, late deploy, TOP >20 % from market median).
Revert: revert this PR.
