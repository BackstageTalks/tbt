# Tennis provider configuration
Before: pilots reference only the default account. After: explicit single-slot selector for Raptor and direct ASH, seven Raptor slots, one ASH key. No automatic switching, quota pooling, external API calls, CDB access or production changes. Offline tests cover duplicate, absent and distinct values. Branch-only audit prints fixed names and status only. No verification of subscriptions. Rollback: leave unmerged.

One job now tests the approved fixed mapping for 14 purposes. Offline only: 30 attempts total across both providers, same-day replay zero using a simulated shared ledger. No live workload, credential rotation or production scheduler enabled. Production requires durable atomic reservations, authorized per-project sources and sinks and existing provider budget checks. No change to other workflows.

Revision supersedes the shared 30 cap. One offline job, independent route budgets with staggered rounding, no balance transfers. Synthetic 28–31 day windows, exhausted/expired/absent snapshots and repeated run checked. Real per-project authorization, isolated data destinations, fresh provider balances and durable reservation backend required before activation. This does not schedule production requests.

Fixed daily targets supersede prorating. Before: 250/241/233/225 per provider over 28/29/30/31 days. After: 250 each, explicit extra work only up to 300 each across all slots. Offline tests verified 500 normal, 50 extra per provider, 0 on replay, missing/expired balances and 299 boundary. Reservation callback now requires provider/day atomic accounting. No live collector or real ledger connected. Rollback by reverting this revision.

Bulk worker components: direct ASH history limit 500 with next_offset, Raptor limit 100 with cursor and paired-gap-only stats details. Local SQLite transactions on a persistent worker, no disposable Actions storage for production. Offline reopen tests: 500 calls across providers, repeat 0, explicit extra 100, repeat 0. Live counts only in separate run 49741005788: ASH 968 valid / 1000, Raptor 191 flags / 200, no embedded stats. No production connection. Requires authorized project queues, durable worker path, live balance adapters and private sinks. Rollback: leave draft unmerged.

### Persistent collection
Before, only reservations survived a restart. After a simulated detail timeout,
the 100-row page was reused, the failed detail retried, and the next cursor
processed. Completed replay made zero requests. Two simulated 500-row pages
across ATP and WTA exhausted one shared two-credit allowance.

External Linux cron entry point after approval (repo root, dependencies installed,
shared RapidAPI budget configured, private persistent directory mode 0700):
`PYTHONPATH=api python3 scripts/tennis_persistent_worker.py --private-dir /private/tennis --plan /private/plan.json`.
Example private JSON input (replace example allowance, expiry and batch):
`[{"provider":"raptor","purpose":"challenger_stats","batch":"day1","remaining":10,"reset":"2027-01-01T00:00:00+01:00","queries":[{}],"verified_gap_ids":[]}]`.
Keep batch stable across retries and use the same opening allowance and reset
per subscription across purposes. Reservations are deducted locally. Refresh
the input at expiry. Only ASH and RAPIDAPI_KEY are used by this entry point.
SQLite stores raw responses privately. No automatic CDB import or deployment.

### One nightly external cron
Before, one expired plan could prevent both providers running. Offline injection
of a Raptor timeout now leaves both simulated ASH pages collected. Repeated
IDs with changing cursors stop after the second page and replay costs zero.
A concurrent nightly invocation fails before requesting data.

Inject RAPIDAPI_KEY, ASH, BLINQ_SHARED_API_BUDGET_URL and
BLINQ_SHARED_API_BUDGET_TOKEN through the host's secret manager.
Use /private/tennis/plan.json with the existing schema, one entry per purpose.
For previous-day Raptor lists replace queries with "yesterday":true.
Fixed historical batches resume across days. For abstract use e.g.
{"provider":"abstract","purpose":"atp_history","batch":"archive1","queries":[{"player":"RogerFederer"}],"remaining":10,"reset":"2027-01-01T00:00:00+01:00"}.
Use verified gap IDs from private matching for Raptor details. Refresh actual
allowance/reset at cycle boundaries. No automatic gap discovery or CDB writes.
The worker admits the first tick from 02:30 until 03:50 local, subject to the UTC cutoff.
Read nightly.json for reservations, newly fetched pages/rows and failures.
Alert on nonzero exit or stale report. Counts are not verified CDB additions.

### Single external HTTP trigger
POST /repos/BackstageTalks/tbt/actions/workflows/tennis-nightly.yml/dispatches
with {"ref":"main"} at 02:30 Europe/Bratislava only after review, merge and provisioning. The external scheduler must deliver a missed spring 02:30 at the first legal tick (03:00); alert on missing health or a missed window. Both autumn occurrences share one durable local-day claim.
This replaces a direct host cron. Do not configure both.
The hosted runner dispatches one fixed command and never receives provider keys,
SQLite files or the private plan. No checkout. Restrict the tennis-nightly
environment to main, set TENNIS_HOST (DNS name), TENNIS_KNOWN_HOSTS (independently
verified host entry) and TENNIS_TRIGGER_KEY (dedicated private key).
Restrict the matching public key in blinq's authorized_keys with
restrict,command="/opt/blinq/run-tennis-nightly" before the key type.
The host wrapper must load private credentials, run the approved checkout
using the command above and propagate its exit status. Check nightly.json on host.
No host or secrets were provisioned. Offline validation covers dispatch shape,
missing credentials, SSH failure propagation and fixed invocation via stub.
Install scripts/run-tennis-nightly at /opt/blinq/run-tennis-nightly (0755)
and keep the shell environment file /private/tennis/worker.env private (0600).
Only SSH_ORIGINAL_COMMAND=tennis-nightly is accepted. No user arguments.


Review #2409 · Rebased on 594139874. Restrict every Abstract purpose to ASH and reject alternate slots. Test inventory and all routes offline. Research worker only, not approved for production quotas. CI pending on this revision. Risk: integration regressions. Rollback: restore 0626c8906614460d1f29010cc3818ec181cc7f42 after checking branch head.

First run: independently verify provisioned forced command, pinned host key, interpreter, persistent private disk, fresh quota and gap plan, shared governor and health monitoring. Do not replay ambiguous legacy batches: reconcile pre-migration quota.db without request identities before activation. After one approved tick inspect nightly.json and reservation totals. Disable external trigger to stop; retain claims through rollback.
