# VALUE: Serve + Return filter default OFF (#2204)

Change: TBT_VALUE_SERVE_RETURN defaults to off in .github/workflows/data.yml
(only explicit 'true' enables it) and in admin offer_flags.py (default False).
Manual enable and the 0.06 threshold stay available in admin.

Why: #2266 added only a private shadow; the 2026-12-13 morning run still had
TBT_VALUE_SERVE_RETURN=true. Missing serve/return stats must not veto VALUE.

Tests: existing tests set the flag explicitly; selector default was already OFF.
No champion, KPI, CDB, odds or other offer rule changes. No provider requests.

Risk: more VALUE candidates may pass when stats are missing; other VALUE
conditions (60 %, odds > 1.80, spread <= 15 %, depth, surface) still apply.
Rollback: set GitHub Variable or admin TBT_VALUE_SERVE_RETURN=true, or revert.
