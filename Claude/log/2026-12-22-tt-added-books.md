# 2026-12-22: TT picks added during the day, all bookmaker dots, average odds

**Change:** the TT board accepts up to 10 daily rows (was 5) and two optional row fields: `added` (picked after the first batch of the day) and `books` (every matched bookmaker with its price; the row price is their mean). The web shows the grey DOPLNENÉ badge, one coloured dot per bookmaker and "Priem. kurz" when there is more than one. Names stay hidden. The detail lists each price. Results show the same dots and use the same price for ROI.
**Compatibility:** boards without the new fields validate and render as before, so this deploys before the TTBT generator changes. Tennis is unchanged.
**Tests:** `tests/test_tt_books_added.py`, `tests/test_tt_result_scope.py`, `tests/browser_tt_card.py` and `tests/browser_tt_results.py` at 390 and 1440 px.
**Not verified:** live rows with the new fields; TTBT must publish them first. **Rollback:** revert TTBT first, then this PR.
