# Task 77-5 — PREPARED

Base inspected: `e14cf4c9f90769cb966735e50e8b2635da66fbb0`; apply only after #1920 is merged and green.
No public offer/KPI/model changes, no provider calls or CDB writes during preparation.

Scope: TOP/VALUE/ESÁ published results from exact existing website pre-entitlement readback, today and yesterday. Compare frozen ledger and local result with live site publication identity (event + publication key + section + market + selection), odds, frozen issued BlinQ probability and correct/void. Missing probability or ambiguous identity is unverified; no reconstruction from raw model probability. Pending issued picks are not automatically classified as missing settlements. Existing offer-authority readback remains unchanged. Site endpoint remains worker-authenticated and now includes frozen probability where available. Browser/member rendering, full historical archive/KPI recomputation not proved. Log aggregate mismatches only, no email/Telegram alert, no write. #1920 supplies empty-env/YAML test; add optional actionlint with no dependency download.

Tests: `PYTHONPATH=api:scripts:. pytest -q tests/test_issued_web_parity_77.py tests/test_telegram_web_parity.py tests/test_workflow_no_empty_env.py`; actionlint if installed.
Revert: reverse this patch only; leave #1920 intact. No historical settlement or issued quote rollback needed.
