# 2026-12-13 — #2305 player photo fallback + short notices

**Change:** Doubles members without a photo now use the same layered avatar (local missing_foto_m/w → initials only if that fails) instead of bare initials. Legacy `/api/v1/player-image/{id}` (intentional 404) is no longer accepted as a photo source. Offer short notices (offer-ux.js all languages, app.js fallbacks, mobile "unavailable" note + de/hu/pl keys) no longer end with a period.
**Tests:** new `tests/test_2305_photo_fallback_notices.py`; existing photo/doubles/v736/asset tests pass locally (30 passed).
**Not in scope yet:** provider initials-placeholder hash detection in enrichment (needs the real PA file); no CDB/model/API change.
**Risk:** low, presentation only. **Rollback:** revert this PR.
