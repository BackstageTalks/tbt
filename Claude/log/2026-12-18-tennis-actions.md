# GitHub-hosted tennis jobs, 2026-12-18

Supersedes SSH for the external tennis-nightly dispatch. Keep both external
schedules disabled until approved. Only main and workflow_dispatch in production.
Existing TBT_DATA_GH_TOKEN must read and push to the private tbt-data state
branch tennis-state-v1. No canonical data or release updates. Use an isolated
branch with only tennis/plan.json, tennis/tda-days.json (initial bytes {}),
and tennis/integrity.json mapping tda-days.json to its SHA256. Never recreate
a spent branch, force push, rewind or edit counters. Protect against deletion.
Require an empty verified history or reconcile prior attempts before first use.

Plan schema version 1. Objects raptor, abstract, tda keyed by exact secret NAME
only. Never put secret values in Git. Each entry must have authorized=true,
reset (ISO with offset), daily_cap and allocated (exclusive net allowance at
cycle start after external spend). Do not top up or roll reset forward without
a new confirmed billing period. Same reset always subtracts all reservations.
TDA requires all seven projects, maximum 5 each. A full daily allocation
stays reserved even on timeout. Nightly requires one or more valid routes per
provider and uses the existing purpose map. Include queries (nonempty list),
or yesterday=true for Raptor segments. Verified gap entries only for matching
gap_day local ISO date. At reset refresh the plan from provider evidence.
An empty plan is intentionally blocked. A missing grant is never unlimited.

Offline tests include a temporary bare Git remote and independent clones,
claim durability, stale checkout, timeout, restart, grant expiry and zero quota.
Linux CI is authoritative for flock and Git transport. No live dispatch.
Monitor nightly and audit via existing health scripts. Risks include credential
scope, Git latency/size and stale grant inputs. Rollback by disabling external
dispatch first, retaining state and reconciling reservations before any change.

The read-only worker endpoint /api/v1/internal/tennis-balances must be deployed
separately before activation. It exposes only validated tennis account counters
and times to the existing live worker token. A fresh (<=60 min) Admin sample
and matching provider or configured reset are required. No synthetic full
balance after a reset. If there is no independent recent observation the
provider must remain blocked. An authorized allocation is still required.
