# Results: page controls above the list, finger-sized controls

- Findings: P2-11 and P2-14 of the re-audit #2722.
- Change: tennis, table tennis and handball Results show the page controls also above the list when there is more than one page. Both sets use one page number; the keyboard keeps its place. On touch the filters, sport tabs, page size, page buttons and calendar days are at least 44×44 px. Mouse desktop keeps its density.
- Tests: `tests/browser_results_top_pager.py` at 360, 390, 768, 1280 and 1440 px; existing Results, table tennis and handball browser tests.
- Limit: 7 calendar days of 44 px do not fit a screen narrower than about 350 px.
- Risk: low; no change of data, filters or access. Rollback: revert this commit.
