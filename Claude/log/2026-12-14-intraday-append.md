Intraday predictions (owner decision 2026-12-14): after the confirmed morning offer, hourly `current-refresh` runs may only APPEND new TOP/VALUE/ACES picks. Already-issued rows are never changed or removed. Controlled by admin switch `TBT_INTRADAY_APPEND` (default on) and `TBT_INTRADAY_CUTOFF_MIN` (default 30 min before start).

- publication.py: `carry_forward_betting_day_market_rows` admits post-confirmation rows only with the switch on and before the intraday cutoff, tagging them `publication_source=intraday`. `validate_no_late_telegram_offer_rows` still refuses any untagged or past-cutoff new row.
- telegram_offer_publisher.py: intraday rows never go to Telegram or the frozen Telegram contract (app-only).
- offer_push.py / function_app.py: issued-authority sync stages one intraday notice per newly issued key set (`intraday-<digest>`). The drain sends the morning event first, then intraday events, deduplicated per event and endpoint.
- Tests: legacy lock contracts pinned with the switch off. New tests cover append and cutoff, immutability, the deploy guard and push dedup. Related subset: 999 passed.

Risk: more offer rows per day; the KPI method is unchanged. Rollback: set the admin switch "Priebežné predikcie" off (instant) or revert this commit.

Review fixes (Codex #2342):
- The member TOP board caps only morning rows at 5. Intraday rows follow, so they are always visible.
- Each appended row stores `intraday_cutoff_min`. Deploy guards without the admin env use it.
- Push: morning versus intraday is decided by the existing morning outbox row, not by overlap with still-visible keys. Overlapping intraday sets announce each pick only once.
