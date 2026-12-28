# 2026-12-28: the daily blend monitor counts real tips again

**Change:** `scripts/blinq_blend_shadow.py` reads the canonical match ID from `id` when `match_id` is missing, and accepts a match whose start was moved when the issued time equals `original_scheduled_at`. The tip must still be issued before both the first and the current start.
**Why:** the production ledger has no `match_id` field, so the daily monitor always rejected every tip. The current start also replaces the first announced one, which rejected most of the rest.
**Evidence:** on the ledger of 27 December the 30-day monitor goes from 0 to 334 settled tips. New tests fail without the change.
**Risk:** none for the site. Aggregate read-only monitor, no selection, probability, feed or data change. **Rollback:** revert.
