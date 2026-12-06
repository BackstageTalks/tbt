# Paired GitHub rate-limit protection (#2169)

- Sync the writer-lock module byte-for-byte from the approved private main `ee26ca945e86224270211404755b49838f47cabe` (tbt-data #232); expected blob `c1512323fc568c5ed6f6d8e95777c4ad3faa9dd3`.
- Port only matching release-store rate-limit handling and offline regression tests; preserve public-specific timeout, URL redaction, transient 5xx and upload 409/422 policy. Retain all app lock tests and update their mock signatures for the new deadline/ownership arguments.
- Exact revision CI (including byte parity and lock-contract) and Claude review required. No local execution claim. No workflow/cron, model, KPI, budget, token or CDB changes.
- Rollback: coordinate both repositories; never remove the byte-parity check.
