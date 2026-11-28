# Telegram compact results — 2026-11-28

Owner approved: one common three-line summary, all four status counts, explicit PENDING/VOID, unchanged settlement, pricing and ROI. Retain conditional exceptional postponed/projection notices and branded link. Existing optional breakdown remains opt-in, not used by automatic delivery.

Observed base: a296955c4ef6c6dfe42cecd876c2789fad097b2f. Private Telegram ledger blob 5e11c99fcd356e1759f5df73b24d7e3b6d2630f7 records original Results 802 (2 WIN, 0 LOSS, 1 VOID, 0 PENDING). Reuse verified one-time reissue with original receipt/count preflight, existing ledger lock/reservation, tests before send and receipt readback. No CDB, provider or model changes. Completion requires PR checks and new confirmed receipt in ledger; no delivery claim before that.

First reissue run 46189802329 failed before ledger checkout/reservation or Telegram send: pytest conftest imports tbt.schemas before script import sets sys.path. Correct preflight PYTHONPATH=api:scripts, retain same idempotency key and receipt/count guards, and retrigger the existing request. No settlement or formatter changes in retry.
