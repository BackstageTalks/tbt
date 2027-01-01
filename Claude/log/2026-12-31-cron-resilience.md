# Scheduler reliability and evidence checks

Draft only. No merge, deploy, production dispatch, provider requests or CDB writes.

- Retry independent odds archive reads without repeating successful creates or spending again. Include the extra reads in quota planning.
- Retry truncated GitHub reads and retain #2802 reconciliation for ambiguous CDB writes. Confirm immutable evidence, digests and exact downloaded bytes before follow-up.
- Serialize LIVE runs, protect rollover, handle quota stops and keep the last good scan.
- Check 21 external plans hourly over four hours. Actions failures and annotations report missed, multiple, stalled and failed runs. Verify CDB evidence, odds file presence and daily feed freshness and picks. Other pipelines rely on their workflow checks. Companion TTBT2 PR #39.

Windows Python 3.12 passed 224 focused tests including corrupted proof, delayed visibility, missing starts and budget stop. YAML and Bash parsed. Read-only smoke test found two cancelled LIVE runs and one missing clock. Hosted permissions not verified.

Risk of alerts for delays above three minutes. Outages exceeding four hours may escape detection. Historical prices cannot be recreated and current partition hashes do not prove every prior field delta. Revert this PR to restore prior behavior.

Review follow-up: classify only an explicit protected auto skip, track daily yield at fixed 22:20 UTC (observed 2026-12-30), reject expired LIVE scans using run creation time before each scan. Missing run metadata blocks scans. Offline scheduler and LIVE tests 18 passed. External summer configuration unverified. Revert follow-up commit to undo.
