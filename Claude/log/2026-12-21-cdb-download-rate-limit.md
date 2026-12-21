# 2026-12-21: Matchstat build waits out GitHub rate limits

**Cause:** `TBT_DATA_GH_TOKEN` is shared by 75 workflows, many running every 10 to 60 minutes. On 20 and 21 December the daily Matchstat build hit GitHub's hourly API limit while downloading the CDB snapshot, so collected draws were not written that morning (runs 50600710296, 50758266570 / build 50760315133).
**Change:** `download_stable_cdb.py --rate-limit-waits N` (default 0) waits up to N x 10 min for the hourly reset, only on a rate-limit error; integrity failures still abort at once. Enabled with 3 in `matchstat-bulk-collect.yml`; build timeout 30 → 65 min.
**Tests:** `tests/test_download_stable_rate_limit.py` plus suites touching the workflow and downloader (92 passed). No provider calls, no CDB change. **Rollback:** revert.
**Follow-up:** a separate token for data downloads, or fewer frequent jobs on this token, would remove the root cause.
**Writer lock (21 Dec):** a reviewed import waited only 20 min for the CDB writer lock and lost twice to daytime prediction refreshes holding the same lock. It now waits up to 60 min (job timeout 180 min).
