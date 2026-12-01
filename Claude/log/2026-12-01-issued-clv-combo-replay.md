# C-023/C-024: append-free aggregate audit (draft)

- Manual-only, default-branch-only audit. Verify private repo, pin archive commit, check both release inventory reads and committed ledger/confirmed-offer hashes, with no writes to the source repo, CDB, published offer, or provider. The dedicated pre-existing read credential must be bound by the owner; never substitute the writer credential.
- Exact immutable issued evidence and confirmed-time gates. CLV is a same source/event/book/side observed pre-start proxy; a verified post-capture archive bound is distinct from an exact timestamp. Unsupported T24 or missing provenance remains unavailable.
- Chronological calibration and a complete 06:01 portfolio replay use only data proven as-of, with invalid starts and unsupported selections failing closed. A single current confirmed offer can prove a day; gaps in historical offer proof are not zero-coverage days. No automatic nomination or promotion.
- Public artifact and log can contain only fixed-key aggregates, no identifiers, raw prices, provider text, or entire input files. Visibility and all model, KPI, collection, and deployment settings unchanged.
