# Results prediction terminology (#2690)

Text only in tennis, table-tennis and handball Results summary/sample, accepted
quote ROI description, empty states, monthly report and bracket result details.
Use grammatically correct Slovak/Czech predikcie/predikce and English
predictions. Keep the compact neutral player marker (PRED.) and its existing
meaning, selection identity and CSS. Match the actual offer-ux today-empty
override. Preserve existing German/Polish/Hungarian translations for changed
English keys (aliases; old keys retained). No data, values, filters, prices,
permissions, model, route, infrastructure, CSS or deployment changes.

Local: exact actual renderer functions in synthetic Node contexts, 9 tests pass;
existing monthly report fixture passes. Full JS syntax checks pass. Existing
browser and source assertions for literal strings were updated. The Chromium
wrapper has no underlying executable here; mobile/desktop browser regression,
screenshots, full CI and independent review remain required. No live accounts,
provider requests, production runs or data read. Rollback: revert this patch.

Claude review: Results browser tests run in real Chromium. Three more existing
tests expected the old wording and were updated (`browser_member_results`,
`test_historical_illustrative_odds`, `test_results_financial_coverage_audit`).
