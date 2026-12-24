# 2026-12-24: TT player photos

**Why:** owner's request: show the TT portraits from TTBT `assets/player-photos` (branch `dot/ttcup-player-photos`), with its own table tennis fallback, `missing_foto_m_tt.webp` / `missing_foto_w_tt.webp` (owner's pictures). Tennis keeps `missing_foto_m.webp` / `missing_foto_w.webp`.
**Change:** TT offer and TT results show a portrait for 76 of the 248 TT Elite players. Files are 144 px face crops, 170 kB together, in `web/assets/player-photos/tt`. Everyone else, and any photo that fails to load, gets the fallback. The feed carries no sex, so women are recognised by their first name.
**Matching:** exact full name, one person in the Elite roster and one in the TT Cup and Czech Liga Pro catalogues. This is a name match, not a verified identity: only two players have documentary evidence. `jakub-nowak` is left out as too common. To remove a wrong photo, add its key to `SKIP` in `scripts/build_tt_player_photos.py`, rebuild and update the list in `app.js`.
**Rights:** the owner confirmed public display on 2026-12-22 for the TT Cup photos and asked for display on 2026-12-24; not independently verified. No source links are shipped.
**Tests:** `tests/test_tt_player_photos.py`, `tests/browser_tt_player_photos.py` (390 and 1440 px, broken photo included).
**Not verified:** production.
**Rollback:** revert; no data or settings change.
