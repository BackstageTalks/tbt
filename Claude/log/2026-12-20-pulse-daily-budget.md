# PulseScore shared attempts (depends on #2472)

Alternate PULSE_BT (20 Dec 2026) and PULSE by Bratislava calendar day. K is fallback only.
Keep UTC months and reserve 12 attempts per future morning (former scan cap), including
today before 04:45 local. Daily 30 and monthly 500 include failed and retried requests.
Workflow serialization and state CAS protect reservations. Crash reservations remain charged.
Ambiguous legacy UTC runs can consume the migration day conservatively.

Offline checks cover the mocked workflow entry point, rollover, retries, crashes and migration.
No provider calls or production changes. Revert this patch to restore #2472 and reconcile
daily usage before re-enabling a reverted collector.
