# One model decision, not another Model Lab (2027-01-02)

Owner request: Model Lab can stay, but the quantity of individual tests, shadow dashboards and messages is too high. Prepare the simplification without merging. This draft is read-only presentation logic, not a model/offer change, a new scheduled job, additional provider calls, a new experiment or data write. Do not merge or deploy from this draft without later approval.

## Intended experience

One private summary with three rows (TEN, TT, HB) inside the existing Admin Model Lab / existing weekly operator update. No new admin tab, notification, workflow, or raw research dashboard. Keep diagnostic detail accessible only on drill-down. Default to `PONECHAŤ` when evidence is missing, stale, contradictory, underpowered or not comparable. `NA KONTROLU` means the existing promotion-review gate passed; it **never** means automatic deployment. Only following the full existing promotion policy, exact candidate+champion digests, rollback rehearsal and explicit owner consent can result in a switch.

At most one designated candidate per sport and market/model problem is presented to the operator; other research stays internal. Do not stop or erase useful shadows merely to simplify view. Inventory each old report using its actual consumers, validated decision and owner, then retire redundant scheduling in a separately reviewed PR only; retain audit history. No automatic promotion, threshold changes, binding quotas or historical ledger edits.

## Source mapping (existing reports only)

- TEN: `api/tbt/services/model_calibration_status.py` already normalizes the private signed snapshot and adds freshness. Read the **normalized** authenticated current status from the existing service. Use its own review gates and same-pair sample; do not combine separate offline/specialist cohorts. This draft deliberately uses the present trusted review signal, not a new success criterion. The existing promotion policy remains authoritative.
- TT: primary `elite/elite-v5-01/score.json` is existing paired V3/V5/market on identical fixtures. Validate equal counts and reuse the producer `passed` gate as-is; it tests the existing priced V5 sample, not just paired winner count. `rule-score.json` is supplemental only, with V3 72%+ and broad V5 60%+ separately labelled. Owner asked to monitor V5 at 72%+; derive that slice from the existing `rule-v5-shadow.json` plus same-current `official.json` using the original result identity and legal score semantics. Do not truncate the 60% capture, relabel historical records, compare independent selection ratios as paired accuracy, or alter thresholds. If the ledger/official snapshot is absent, the 72% slice is unavailable, not zero. All TT inputs must come from one verified private state revision and producer time; no new collector/report or output write.
- HB: `HBT2/hbt.py evaluate` produces an offline baseline (1X2 accuracy/log loss/Brier and goal MAE). This is not proof of current serving champion or candidate, and should appear as such. Do not fabricate a contender or turn a single offline baseline into readiness. A future exact current-pair producer can reuse the existing evidence if available.
- Data coverage: keep existing DB gap diagnostics, but present their current per-model input scope, period and denominator through the same unified operator view, not a single blended %; no historical/archive-only rows promoted to model-ready. No new collection job.

## Run locally, using independently verified existing private artifacts

`python scripts/model_decision_digest.py --ten TEN_NORMALIZED_STATUS.json --tt TT_RULE_SCORE.json --tt-paired TT_PAIRED_SCORE.json --tt-shadow TT_V5_LEDGER.json --tt-cards TT_OFFICIAL.json --tt-observed-at VERIFIED_UTC --hb HB_EVALUATE.json --hb-observed-at VERIFIED_UTC`

Optional `--format json` gives the same three rows as structured aggregate data. With no inputs, all three safely read PONECHAŤ/missing evidence rather than zero performance. Dates must be producer evidence, not local file modification time, and the paths must be from an authorized private reader; this renderer does not authenticate files and cannot serve as an approval record. Optional sources may be omitted. No token, HTTP client, output write, mutation or CI/production integration. Only synthetic data in tests.

`python -m unittest discover -s tests -p test_model_decision_digest.py`

## Integration review (next step, not done here)

1. Codex: review aggregator and source contracts, identify existing private authenticated readers for TT/HB, and confirm one current candidate per sport/market; validate actual producer timestamp and immutable evidence. Verify exact paired TT source and the 72% subset against the same immutable state, never merge history or label all 60% records as 72%. Never use an operator digest as a promotion gate.
2. Claude: wire existing Admin view to a **private authenticated read-only** summary from existing writers/readers; show only three status rows by default. Reuse green-glass styling, mobile/desktop screenshots before/after; no public JSON or new cron. No obsolete report shutdown until consumers checked. If private source cannot be accessed, explicitly show no evidence. Keep current diagnostics available to technical agents.
3. Verify exact status readbacks, no duplicate reports/notifications, no new provider calls, no API keys/logged private rows, no model or ledger writes, no public frontend data exposure. Existing CDB/HDB/TDB 99% initiative is independent and unchanged. Keep GitHub PR as draft.
