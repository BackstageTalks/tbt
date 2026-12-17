Matchstat Hlavný/B/BT/D/K/L/M. Add BT and L to guarded account discovery via MATCHSTAT, quota reporting and bulk workflow. Unchanged 50/key, up to 350 attempts for seven unique credentials. No schedule or CDB changes.

Offline Windows collector tests (bootstrap stub) 18 passed, one pre-existing path failure in test_pair_past_matches_skips_non_winner_first reproduced on base 11a54c2. Synthetic quota files B/BT/D/K/L/M and admin ordering checked. Live subscription and readings unverified. Revert squash to roll back.

Relay 21 additional account snapshots via the private quota publisher and receiver. Explicit raptor:RAPIDAPI_KEY[_slot] (shared key names must be provider-qualified), ASH[_slot], TDA[_slot] map to raptor, ash, tdb IDs. Offline mocked POST and storage verified 21 distinct rows plus separate Matchstat/Raptor BT files. Draft collectors #2401 and #2404 are not running from this change. No live quota validation.

Admin displays the 50/account/day and 350/provider/day caps planned in #2401. Offline report with empty storage checked all 14 accounts. Revert policy text if plan changes. No change to scheduling.
