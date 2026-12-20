# Storage timeouts and readiness probe

- **Change:** Azure Table/Blob clients get explicit timeouts and bounded retries (azure-core default was 300 s per attempt). The UI-config retry loop stops after 4 s. New anonymous `GET /api/health/ready` reports storage and feed state; the existing UI watchdog reads it. `/api/health` is unchanged.
- **Not changed:** no caching of `v1/ui-config`, because Admin publish/read-back needs the exact current revision. No model, offer or Telegram change. Production host in automation unchanged.
- **Tests:** `tests/test_readiness_storage_timeouts.py` and the existing suite; 8,273 passed, 4 skipped locally (Python 3.11).
- **Risk:** a storage stall now returns 503 or the existing fallback sooner instead of hanging.
- **Rollback:** revert the PR; no data migration.
