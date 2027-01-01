# TML Challenger 2022–2023: isolated read-only source delta review

No scheduler, provider quota, model, canonical writer, or automatic import. The
existing November 16 source archive was already processed by the guarded CDB
intake; **do not** replay all 44 files. This is a separate checksum-pinned private
source delta only, and the previous owner approval of historical noncommercial
source reuse is not a new authorization for a production write.

Source attribution: [TennisMyLife Match Database](https://stats.tennismylife.org/tennis-match-database).
Its public terms permit noncommercial research and prohibit raw redistribution;
do not publish source rows or private identifiers.

## Actual source evidence

The owner-provided November archive and nested ZIP matched the independently
recorded exact SHA-256s. Two current public CSVs were actually read and compared
to the corresponding original November CSVs. Source-only context equality uses
unique tournament ID, ordered native ATP player IDs, draw round and full score.
The website's tournament-week date is not an event date or provider ID.
Native tournament+match coordinates alone also changed on some old matches.

| Season | Prior rows | Current rows | New source contexts | Strict-valid new | Prior incomplete now strict-valid | Changed valid held |
|---|---:|---:|---:|---:|---:|---:|
| 2022 | 5,384 | 5,725 | 342 | 330 | 76 | 7 |
| 2023 | 5,688 | 6,060 | 372 | 352 | 79 | 4 |

Private ZIP `tml-challenger-delta-2022-2023-20270101.zip` contains **837**
source-only observations, exactly 406 and 431 per year, plus its manifest.
Eleven existing-valid but changed results are excluded, not overwritten.
All 837 passed the existing typed count/ratio registry and complete score checks
(55,110 source typed count/rate fields, not independent data or canonical gain).

Exact private artifact:
- ZIP SHA-256 `1bf903f7d65b298bb51d2b9e50aeebb691b6d9465274549d7c6e1f7c7fa5ac53`
- manifest SHA-256 `5debd0e1d575510bfe3e63ea9674a2c76bf015ffa55681b9d272b108fc48595b`
- 2022 original (Nov) `d95fa0a4bf8a1986394d4083a932ed6ca86eee14bfb741519a209a022ebcdc6d`
- 2022 original (current) `e67750b2972e8c3b45dc0fcd5e4094250bf8be5b259a8496ba2d25fb228acbf5`
- 2023 original (Nov) `ee3a2128d89a1946537102afbf779a0dd2953cc48488e43c7e663d2c2fae74a4`
- 2023 original (current) `f73e1b4942505df68218057c17b123792ca164d4e9e8b9fef5d5847e66f067b4`

The private artifact belongs to the owner; deliver it only through a private
authorized file channel. Do not put raw data in this repository or into an
automatically watched ingestion folder.

## Private runner, explicit owner-approved read-only use only

1. Obtain the exact owner artifact and verify the ZIP checksum.
2. Use existing scoped **read-only** research App token and
   `scripts/download_stable_cdb.py` for current coherent snapshot; independently
   verify current remote manifest again after the snapshot (as the existing
   tool does). Do not use any stale local history as current evidence.
3. Obtain the existing independently authenticated ATP player crosswalk from
   the private identity release; independently attest its current SHA-256.
4. Execute the helper locally. Nothing is written to the canonical snapshot,
   remote repository, or web:

```bash
PYTHONPATH=api:scripts python scripts/tml_challenger_delta_review.py \
  --bundle "$PRIVATE_INPUT" --history "$CURRENT_CDB" \
  --receipt "$CURRENT_SNAPSHOT_RECEIPT" \
  --expected-current-manifest-sha "$INDEPENDENT_REMOTE_MANIFEST_SHA" \
  --crosswalk "$PRIVATE_ATP_CROSSWALK" --crosswalk-sha256 "$CROSSWALK_SHA" \
  --out "$PRIVATE_NEW_OUTPUT_DIRECTORY"
```

The existing manifest, identity, score and typed field comparison functions
are reused. Both-player crosswalks are revalidated against current CDB names;
only eligible completed Challenger singles enter the context review. An exact
full set tape, one-to-one contextual match and conflict-free typed fields can
yield provisional NULL-field names. No stat values or importer-ready records
are emitted. Any non-NULL conflict holds the whole match.

**All records remain review-only**. The report's `verified_canonical_new_cells`
and `ready_for_cdb_write` are always zero. An independent native provider-event
witness, source rights for intended use, exact current NULL-only delta and
existing governed single-writer backup/CAS/readback are separate requirements
for a future explicit write approval. Do not dispatch any existing import
workflow using this review artifact.

No canonical bytes were available to this source-only preparation. No claim
of new CDB statistics or coverage is made.
