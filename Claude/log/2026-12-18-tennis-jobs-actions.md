# 2026-12-18: Raptor + API.SH (02:30) and TDA (07:15) run on GitHub Actions alone

**Before:** nightly needed an SSH host that does not exist; TDA needed a hand-written daily grant; nothing generated the nightly work list. Draft #2439 needed a balance reading under 60 min old, which only the job itself produces.
**Change:** state lives in `research/tennis-jobs/` on tbt-data main (no extra branch), updated by compare-and-swap: day claim, then a checkpoint per 10 requests. Work list comes from CDB gaps. SSH worker, SQLite ledgers and manual grants removed.
**Accounts:** Raptor main Challenger, B WTA125, BT predictions, D ITF men, K ITF women, L tournaments, M rankings. TDA seven fixed scopes. `accounts` input switches them. API.SH: main ATP history, B WTA history, BT Elo, D profiles, K charting, L player list, M surface reports; `ash_accounts` switches them. Owner confirmed 2026-12-18 that the seven keys belong to seven different people, each collecting their own part; this supersedes the single-account note of 2026-12-15. Not verified with the provider.
**Limits:** 30/day and 960 per 31 days per account (Raptor, ASH); TDA 5/day per project. 401/402/403/429 stop that account only. Timeouts are never resent. A failed day counts as fully spent.
**Unverified:** parameters of Raptor `/predictions`, `/tournaments`, `/rankings` (a 400 is recorded and retried after a week); subscriptions of the non-main accounts. API.SH `players` parameters are also unproven; charting (K) is idle because it needs a match reference.
**Adapter:** Raptor calls go through GuardedRapidApiHttp (approved small-plan host, 5 calls kept, missing quota header stops the account).
**Alert:** each job fails red if the other, active in the last 4 days, has no finished report.
**Tests:** tests/test_tennis_jobs.py, tests/test_tda_audit.py, no network. **Risk:** free quota only; no CDB write. **Rollback:** disable both crons, keep `research/tennis-jobs/`, revert PR.
