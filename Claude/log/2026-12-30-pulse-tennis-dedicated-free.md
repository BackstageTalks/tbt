# 2026-12-30 – Pulse tennis dedicated free mode

- **Change:** opt-in free mode requires each explicitly configured bookmaker's own credential. Missing or aliased slots skip with a reason; no fallback to PULSE_PRO. Explicit three-book list accepted; existing default and flag-off behavior unchanged. Refusal/429 terminates that slot. UTC monthly hard cap 500 and durable CAS before every request stay unchanged.
- **Tests:** 14/14 focused offline tests, including actual mocked free and paid entry point, missing key, duplicate alias, refused/429 slot, cap, UTC boundary, crash reservation, replay and quota report. No API/provider calls or production changes.
- **Risk:** incorrect/absent dedicated slot means no quotes from that book. Provider support must confirm independent key mapping and reset/limits before activation; no shared fallback or unverified aliases. No config, cron, model or CDB change.
- **Rollback:** revert this PR if required; do not activate the old fallback path. Keep the free flag off until approved; preserve all existing usage counters and receipts.
