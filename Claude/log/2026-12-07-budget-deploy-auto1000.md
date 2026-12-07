# 2026-12-07: budget deploy unblock and auto-fill cap

Owner approved the December 7 candidate as-is. Failed deploy 47884779235
stopped at the morning-offer freeze (one extra TOP). Read-only audit
47895308960 verified 4 TOP (3 exact issued, 1 unissued), 28 exact issued
aces, 0 VALUE, and passing market/prediction/Telegram candidate checks.
The older snapshot has only 20 aces and is not authoritative here.

Scope: serving preparation only; the explicitly dated exception accepts
that exact count pattern only when both the real and target betting day
are December 7 and the extra TOP's feed/ledger start clocks are past.
No feed mutation, no new Telegram sends, no CDB write. All independent
publication/receipt/serving guards stay active. The standard confirmation
cutoff remains unchanged. Other betting days use the original guard.

Auto fill: 1,000 cap in both workflow and offline argument validation;
explicit client pace 6/s only in live auto job, shared pacing stays required.
Other lanes, input defaults, shared limits, schedule and locks unchanged.
Extend existing authenticated GET deployment readback to assert and print
ITF limit 1,000 alongside global limit 14,500.

Tests: add date/shape/cutoff and non-mutation regression tests plus cap/pace
tests. Execution pending CI; private incident data verified only by the
prior read-only audit, not by this new revision. Production deploy and
first real collection must be independently verified before reporting success.

Risk: exception fails closed for a changed incident candidate; no broad
bypass. An already-started unissued TOP remains unissued under the existing
confirmation cutoff. Rollback: revert this PR; do not revert budget service
or change the provider quota.
