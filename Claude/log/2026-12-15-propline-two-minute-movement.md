# PropLine movement every two minutes

Prepared on c45ccf4c. External dispatch usually arrives at :06 UTC. Use 30 slots
from the actual start, one board per slot, the existing serial workflow group,
one schema-1 gzip per run and the same 23:55–00:05 UTC pause. Keep the shared
hourly supplemental account until reserve or HTTP 401/403/429. No PROPL, no
event details, no change to picks, reader logic or CDB. Log gzip bytes.

Offline checks passed on Python 3.12. The snapshot, movement, odds_snapshot,
propline_live and harvest suites passed 75 tests, including 9 workflow tests.
With the same observed changes and receipt times the reader produced identical
series for 646 events, 603 with movement. The dense test also checks the
24-point limit, first/last prices, withdrawals and the pre-start cutoff.

14 Dec UTC, 24 SHA-checked private files, runs 49182756167 through 49415799884.
263 successful calls, 181,654 base quotes, 144,338 changes, 3,074,419 bytes.
Offline replay of those start times gives 715 calls. Replaying only the observed
states at two-minute ticks yields 3,083,109 bytes. Walking the observed states
forwards and backwards at every tick yields 417,320 changes and 5,915,310 bytes
(1.92x). These are compression tests, not new production quotes or an upper bound.

Scheduled run 49635332238 on c45ccf4c, archive f69eab8d, 11 calls, 9,112 base
quotes and 6,499 changes. L returned 4 nonempty boards, BT returned 3. Quota
upload succeeded. Replaying those counts through the admin report produced
both cards. No signed-in browser check. No manual dispatch or live probes.

Risk and rollback. Faster markets can produce more changes. Compare a full
scheduled day with the baseline before accepting the size gate. If above 3x,
pause via PROPL_SNAPSHOTS_DISABLED and review dictionary-coded quote IDs.
Revert this PR to restore the previous cadence. No archive migration needed.
