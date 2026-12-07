# Sackmann follow-up: canonical holds and shared score evidence

Decision: #2169 comment 7472574525, follow-up to #2173 f32c8e4587becef668da06517f2752b948a8ec91.
- Hold by canonical player ID across external aliases; keep the existing hold evidence and exclude held players from either route. Count distinct held players and additional matches excluded by hold.
- Check independently observed losing-side set tiebreak points even when games are missing. Standard pilot/season retains exact-score admission and calls the shared validator; it does not gain rule B/C admission.
- Strict major-conflict gate becomes <3% of the pre-new-quarantine matched cohort. 77/5405 qualifies only after a new successful dry-run and all other gates. Exactly 3% fails. No change to field-conflict definitions, writer lock, reviewed main, immutable evidence, NULL-only or independent readback/repeat-zero requirements.
- Add regression tests for new and existing confirmed aliases, full and partial TB evidence in either orientation, strict 3% boundary and hold report counts. Tests have not been executed in the connector; PR CI must verify them before handoff.
- Risk: more contradictory matches may be quarantined and the new dry-run counts can differ from the previous report. Rollback: revert this PR before any live write; do not revert persisted canonical values blindly.
- No live data, model, quota, schedule, or provider calls changed.
