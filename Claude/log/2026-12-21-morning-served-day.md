# Morning readback diagnostics (#2300)

The daily audit now requires the served day to match the target. The live alarm distinguishes stale, incomplete, zero TOP/VALUE and absent same-section issuance proof. A zero still raises the alarm. No recovery, delivery or selector changes.

Local pytest on health_morning, morning_reliability and morning_deadline against 3932f7cf plus this change passed 42 tests. The 50749672502 serving readback confirmed a current day with zero TOP/VALUE. The earlier alarm alone cannot establish what was served then.

Risk: partial counts or missing served dates now alert. Revert this commit to restore the previous checks. Deployment and natural alarm verification pending.
