# 2401 — external dispatch, pending approval

2026-12-17. Supersedes the pilot configuration. No activation or canonical writes.

Use one Bratislava dispatch at 02:30 (spring gap 03:00, fold once).
Require restricted SSH forced command, main-only environment, verified host key, private
persistent disk pinned by /etc/blinq/tennis-volume.uuid, trusted daily plan and shared RapidAPI history guard.
Use only fixed PURPOSES pairs in main/B/BT/D/K/L/M order, separate ASH and RAPIDAPI_KEY suffixes.
Plan per purpose requires stable batch and queries, as_of local YYYY-MM-DD, daily_cap,
subscription_limit, remaining (net dedicated balance), reset with timezone. Reconcile legacy cycles.
verified_gaps entries require id, cdb_id, unique=true, missing_fields list.
Only trusted externally verified CDB identities are admissible. Do not copy work to another key.
Offline test_tennis_dispatch.py and persistent worker tests cover replay, failures and paging.
Check private nightly.json plus scripts/tennis-nightly-health.py after 04:15 local.

Health monitor needs gh actions read and paging on nonzero exit. No monitor installed.
Risk: stale externally supplied grants. Stop external dispatch and preserve evidence on failure.
Require green CI, independent review and explicit owner approval of exact SHA.

2026-12-17 owner limits: 50 attempts per account per Bratislava day, 350 per provider per day, 1000 per account per billing cycle. Lower approved grants and remaining balance prevail. No extra allowance. Full use lasts 20 days. Existing list pages 100 Raptor, 500 ASH history. Offline scheduler, SQLite restart and cycle boundary tests passed. Store-level synthetic two-page readback 200/1000 IDs, replay zero. Windows lacks POSIX directory modes and flock, full Linux dispatch test pending. Rollback by reverting the limit changes before activation. Preserve ledger.
