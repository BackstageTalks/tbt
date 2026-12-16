# 2026-12-16 — Weekly Tennis Abstract Elo snapshot via API.SH

**Why:** the Oct 2026 Elo audit (run 38630590712) got HTTP 403 from tennisabstract.com (`ta_fetch=blocked`), so no external Elo exists. API.SH has no date parameter, so history only accrues from now on. Bulk match history rejected: main-tour 2024–2026 serve/aces fields are ~98–99 % filled (run 49670150402).
**Change:** `apish_reference_snapshot.py` + workflow: Tuesday 10:37 UTC, 2 free credits (ATP+WTA surface Elo), validated and archived create-only to private `research/apish/<day>/`. Manual `probe` (6 credits) also samples surface-speed and one player profile per tour.
**Guards:** single `ASH` account only; no CDB, model or offer writes; invalid/stale board is not archived and the run fails. Off switch: variable `APISH_SNAPSHOT_DISABLED=true`.
**Tests:** tests/test_apish_reference_snapshot.py. **Rollback:** revert PR.
