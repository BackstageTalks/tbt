# Matchstat: own free quota, not the paid TennisAPI budget

- Probe run 48903880309 (00:10 UTC) stopped before any data: the call went through the shared TennisAPI budget, whose history window/night caps do not apply to the separate free Matchstat subscription.
- Matchstat now uses a no-op shared reservation; its own `x-ratelimit-requests-remaining` header stays mandatory and fail-closed. Probe runs with provider reserve 0 so the single allowed call's payload is kept. Guard reason is now reported verbatim (no secrets).
- `GuardedRapidApiHttp` small-plan reserve range 1..50 → 0..50 (still small-plan hosts only).
- Tests: 14 pass. Rollback: revert PR.
