# Aces only at a real price, empty GitHub answers, dots

**Owner decision (2 January 2027):** aces and most aces are offered only with a real price, at least from the API. A Slovak price replaces it and gets its dots. No "BlinQ kurz", no "Bez overeného kurzu".

- Publication: candidates without a real price are not issued (`priced_candidates`). `offer_shadow` still records them. Matches already issued keep their ledger row.
- API and web: the current offer hides aces without a real price, so tab counts and access slots agree.
- `price_most_aces`: a Slovak price now also replaces an API price.
- `release_store`: a rename that GitHub commits but answers with an empty body is verified by asset ID for the prediction release too, as it already was for the data release. This stopped run 53171726900 on 1 January.
- Dots of three bookmakers no longer cover the label under the odds.

**Impact:** in 11 runs from 28 December to 1 January no ace pick had a Slovak price, so both ace tabs can stay empty until a source offers prices.
**Unchanged:** model, projections, results, ROI, ledger, other markets.
**Rollback:** revert the PR; no data to restore.
