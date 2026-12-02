# #2024: read-only market-anchor shadow evaluator

- Change: `scripts/market_anchor_shadow.py` compares champion probability, de-margined market probability and logit blends (w_model 0–1) on settled published match_winner picks (TOP/VALUE/PRIME): Brier, log-loss, accuracy, chronological 60/40 holdout, per-section and per-competition W/L, flat 1u ROI with 95 % day-block bootstrap, and a TOP rank-1 what-if limited to published rows. Ledger is read from the private release and verified against release digests and `_tbt_bundle_manifest.json` (fail closed). Output is aggregate-only with a fixed key allowlist.
- Workflow `market-anchor-shadow.yml`: manual + weekly (Mon 07:17 UTC), `contents: read`, existing read-only data token, JSON as 30-day artifact, markdown only to the job summary.
- Tests: `tests/test_market_anchor_shadow.py` (manifest/digest mismatch, blends, holdout split, seeded bootstrap determinism, no names/raw values in output).
- Risk: read-only; no writes to tbt-data, no paid APIs, no model/KPI/UI change. Rollback: revert the PR.
