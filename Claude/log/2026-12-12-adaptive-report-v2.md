# Accept the active quality-first queue in hourly evidence

Run 49020308010 verified its partition but failed at the v1-only summary. Accept the exact v2 policy alongside v1. Keep all independent readback, cohort and usage reconciliation checks.

Offline replay of the archived download and readback reports returned VERIFIED_NO_GAIN for 21 requests. 115 adaptive and fallback tests passed, including live queue schema compatibility and unknown policy rejection. No provider calls or CDB writes during replay.

Risk: subsequent authorized fallback steps can now run under existing limits. Revert this PR to restore v1-only reporting.


Review #2409 · Rebased on 594139874. Retain focused regression tests and recheck current main integration. CI pending on this revision. Risk: integration regressions. Rollback: restore 2e8d79490eb2cb37dc9c50213d6727e859fee310 after checking branch head.
