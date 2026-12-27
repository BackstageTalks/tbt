# 2026-12-27 — DF exact-scope discovery

## Change
Use the existing strict double-fault contract parser during primary market prefetch, so a cross-book, source, timestamp, market or structural pseudo-pair cannot suppress the already-budgeted optional PropLine fallback. Valid primary DF and existing ACE discovery are unchanged. No model, threshold, cap, schedule, canonical data, or UI change.

## Test evidence
Exact base: `4e206a4451916c0fb923eb2b3c71b51389af0796`. Offline network-blocked focused controls: 36 existing checks passed before/after; four synthetic tests reproduced three failures on the old code and pass on the candidate. A synthetic invalid primary pair now reports zero complete DF rather than one, and can recover an exact secondary pair. A valid primary pair continues to avoid unnecessary alternate-market calls. No actual provider requests were made in local testing.

## Risk and rollback
In an event where invalid primary data formerly masked missing DF coverage, the existing optional fallback may do additional work inside its unchanged budget and event cap. This is coverage alignment, not an assurance of a live eligible offer. Review full CI and require owner decision before merge/deploy. Revert this isolated commit if the discovery behavior regresses; no state migration or data rollback required.
