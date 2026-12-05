# Show successful self-service FREE reactivations in Admin account activity

- Adds a compact **Reaktivácie FREE** count and filtered list beside **Ostatné udalosti**. Uses the existing admin-only activity endpoint, retention and refresh. No outbound notification and no changes to membership eligibility.
- Classify a self-service transition from expired to active FREE/ROOKIE only following readback of the successful change. A paid downgrade still generates its existing separate Telegram cleanup record and count. The new activity record does not duplicate contact fields.
- Verified locally: 37 targeted authentication, inactivity and activity/storage tests; Node syntax and actual admin renderer check passed. Existing Chromium activity tab test extended (hosted run still required). No real user activation or storage write performed.
- Rollback: revert this change; no data migration. Existing flagged events remain in the normal retention window.
