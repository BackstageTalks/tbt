# TOP by blend with a separate late-price budget (B2)

**Change:** default-off `TBT_TOP_BLEND_SELECT`, requires the verified B1 quote map. The model floor and tournament tier are removed from new TOP selection only; rank by blend then event ID. The 1.50 odds boundary, allowed singles competitions, data depth, surface, price and identity guards remain. A strictly evidenced new Pulse price on a previously unpriced same-model match can occupy one of five added slots, independently of morning five, with an immutable explicit added flag; refinements are not added picks. VALUE policy remains unchanged.

**Evidence:** 140 local B1/B2 offline tests passed. Approved frozen operational snapshot replay, Oct16–Dec27, 67 mornings; code-default current selector with market blend on, vs strict verified B2: 139→49 picks, 127→43 settled, 31→52 zero-pick days. Hit rate 56.69%→62.79%, paired day-bootstrap 95% delta CI [-4.79,+18.24] pp; log loss .67408→.65063, CI [-.06919,+.01916]; average price 1.6963→1.6755; unit ROI −5.75%→+3.28%, difference CI [-9.92,+30.86] pp. Zero strict new-price arrivals. NOT_PASSED: more zero-pick days. No claim of profit; no activation recommendation.

**Risk/rollback:** default off, no deployment, provider requests, DB/ledger writes or historical holdout. Runtime NOT_MEASURED. Keep off.
