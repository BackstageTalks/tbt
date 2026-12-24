# Read-only score and level correction proposals

**PREPARED; not a production correction batch.** Base `3f151cc203bf2457ac69c4ab6819894c94b875e4`. Task 5: suspected ~1,290 reversed set/game rows and Slam-level mismatches. Current CDB asset bytes unavailable; exact count and actual candidates remain unverified. No CDB write, provider requests, cron changes, model/feature changes, deployment or new backup.

## Evidence and risk
The existing `scripts/fix_cdb_stats_orientation.py` is a broader full-stat swap based on service/return-rate heuristics, not an exact score-only correction. Synthetic replay of exact base staging accepted a plausible winner with .55 service and .40 return rates and swapped every paired stat incl aces. Those rates do not disprove a tennis winner. Base `parse_event_score` parsed valid 4:6 4:6 even when the caller's canonical winner is p1; the parser does not take a winner argument. Raw score orientation must be cross-checked before any corrective proposal. `FeatureBuilder._level_value` maps generic ATP to 0.35, Grand Slam to 1.0; the existing tiers service has native tournament edition and uniqueTournament mappings, but feature inputs still use stored level. No claim about actual affected current CDB rows.

## Change
`scripts/audit_cdb_score_level.py` is an isolated report-only oracle. Two private JSON arrays: canonical `MatchRecord.to_storage_dict()` candidate rows and already archived native TennisApi event objects. Verify both file SHA256 against independently pinned evidence before parsing. Digest verifies bytes, not source authenticity; use trusted archived witness, never reconstructed values. Strict exact native event ID, players/order, UTC start, tournament edition, round, finished status, singles, winner and explicit format check; complete conventional score must be an exact full reversal. Only proven present paired score facts proposed; no aces, DF, service stats, ranks, odds, other context, aggregate contradictions, missing pairs, tiebreak points, identity quarantines or best-of updates. Level proposal uses native Slam category -100 plus known stable Slam uniqueTournament and consistent edition mapping, confirmed main-draw round/format and score. Unknowns block, not guessed. Default report aggregates counts; `--private-details` for approved private local evidence only. No apply mode, provider/network client or output-file/DB writes.

Example (private local input only):

```
python scripts/audit_cdb_score_level.py --candidates candidates.json --candidates-sha256 <pinned-sha> --witnesses archived-events.json --witnesses-sha256 <pinned-sha>
```

## Verification
`python -m pytest -q tests/test_audit_cdb_score_level.py tests/test_tennis_score.py`: **47 passed** on isolated environment with pinned pandas/NumPy/PyArrow. Synthetic reversal/unchanged, swapped provider side, BO5 third set, winner/ID/date/round/edition/identity quarantine conflicts, unsupported format, partial or contradictory score, stale/conflicting mapping, duplicate witness, pinned digest and CLI input byte preservation tested. No external API or production files.

## Remaining gate and rollback
Actual candidate count and cause distribution are blocked on the fresh CDB and exact archived witness export, not inferred from prior aggregates. The tool intentionally omits uncertain historical events; validate source lineage and exact draw/edition, rather than reducing admission gates to hit an expected count. Claude review the exact draft; a future approved writer must be a separate reviewed change with independently verified canonical manifest, backup, global writer lock, compare-and-set/readback, and model impact holdout. This PR itself cannot write data; revert the one commit to remove the diagnostic.
