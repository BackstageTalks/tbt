# CDB auto statistics collection

Apply existing same-event identity quarantine to automatic fill even without an hourly phase. Prefer finished matching pairs within the same UTC day and existing queue groups, retaining paid ATP/WTA balancing and ITF tail. No new provider, quota or write path.

Offline comparison against 7d8dfc3d on synthetic records: both new regression scenarios failed before and passed after in an isolated function harness with simulated records and quality readiness. Compiled both Python files. Full pytest pending CI. No measured live gain. Risk: same-day ties change and unresolved identity conflicts remain deferred. Verify next approved natural run via actual detail requests and persisted NULL additions. Rollback by reverting this PR.
