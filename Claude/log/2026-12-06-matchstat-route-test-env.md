# Matchstat route test environment isolation

- Change: clear `PRIMARY_REVALIDATION_SHA` in the synthetic Matchstat route fixture; assert a nonempty valid-format SHA is rejected for Matchstat. Production workflow and safeguards are unchanged.
- Evidence: failed dry-run 47670677813 at main `288a30e36598b91f7d1e2d65142adf018aef11ec` (86 passed, one failed). Local isolated Bash route reproduction using the exact inherited SHA from that run rejects the original fixture, accepts the cleared fixture, rejects seven negative cases (including the inherited SHA and a synthetic valid-format SHA), and accepts the synthetic TennisAPI route with the inherited valid SHA. This is a route-only reproduction, not the full CI suite. Full CI and exact-head independent review remain required.
- Risk: test-only; no production/data or budget change. Rollback: revert this PR if necessary; no CDB rollback needed because this PR writes no CDB data.
