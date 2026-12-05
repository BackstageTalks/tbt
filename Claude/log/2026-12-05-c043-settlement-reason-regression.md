# C-043: exercise the real settlement diagnostics type in the pending regression

- Follow-up to #2099: pass a typed SettlementAttempts carrying cap, budget,
  deferred and other reason-only outcomes. No production logic changes.
- This now exercises the lookup-evidence checks, instead of passing only
  because the ordinary dict is rejected at the call boundary.
- Parent #2099 hosted CI run 47513224616 passed. Follow-up test evidence is
  recorded separately; the parent run is not proof of this revision.
- Rollback: revert this test-only change. No provider, deployment or CDB action.

- Hosted CI on test revision `aec3004a0aba3926ecb29e15cceafce63e389115`: [run 47520210282](https://github.com/BackstageTalks/tbt/actions/runs/47520210282) passed full backend and browser checks. This line is documentation-only; the new exact head has its own checks.
