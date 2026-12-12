# Append private issued and closing price receipts

Use the existing board after successful independent readback. Read the small
confirmed daily offer and validate the release, manifest and checksums. No
additional odds requests, new scheduler or paid endpoints. Create one immutable
private companion partition in data/odds-snapshot/v1/clv with the existing
CDB writer lock and readback. Never rewrite a match or public prediction.
This journal is separate from canonical historical parquet partitions.

Record the issued price, last comparable observation and strict 5–10 minute
window separately. Missing, conflicting or unpriced quotes keep null CLV.
Use the publication hash across slots and retain the latest eligible receipt,
not one bet per snapshot. Final reports must exclude observations after an
earlier verified actual start. Provider 1 is provider-level only. Never infer
a bookmaker. Unsupported markets and sparse 30-minute collection leave gaps.

19 offline checks passed. Private dry run verified 30 publications and zero
eligible closing pairs for the first board. No paid calls. Revert to stop
new companion partitions without deleting prior evidence.
