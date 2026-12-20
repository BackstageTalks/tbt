# 2026-12-20: Slovak match winner prices for TOP and VALUE

**Change:** the stored PulseScore offer also carries the two-way match winner. It prices only matches of the betting day that the primary API and PropLine left unpriced: the best Slovak price for the model's pick, with both sides taken from that one book. No extra provider call.
**Unchanged:** the model, TOP/VALUE rules, existing prices and issued picks. The web shows the SK mark at such a price.
**Expected effect:** small in the off-season (about 18 non-UTR singles priced on 20 December, most of them already covered). **Evidence:** offline tests. **Rollback:** revert PR.
