# Generator for the 24.11 dedup restore input (code only, no data)

- `scripts/gen_dedup_restore_input.py PRE_DIR POST_DIR OUT.jsonl.gz DEDUP_STAGE.jsonl` builds NULL-only staged-stats input from the verified prewrite backup for keepers of the 2026-11-24 dedup (run 45490719990).
- Orientation proven by player ids or normalized names (ambiguous → skip). Only importer-ALLOWED + score fields. A field is offered only if its whole conflict_family is absent on the keeper. Conflicting duplicate sources are dropped.
- Local result against CDB dd6e7b43: 674 matches / 7,894 values (score-derived). All 674 checked: sets won agree with the stored winner, total = p1 + p2 games: 0 inconsistencies. Return-win values (~16.4k) are 1 − opponent serve win and already derivable; 322 flipped pairs already hold their values under swapped keys.
- Data is NOT committed here (public repo). The input must be generated on a runner from private tbt-data sources and fed to cdb-staged-stats-import.yml. See the follow-up PR.
- Rollback: delete the script; it writes nothing by itself.

## C-040: private runner rehearsal

- Pin the private prewrite and evidence releases from dedup run 45490719990,
  attempt 1. Verify complete SHA256SUMS inventories, the evidence binding to
  the prewrite bundle manifest, the affected Parquet manifest hashes, and exactly
  36,775 mapping rows before generating score-only input.
- The active request is dry-run: 674 keepers, 7,894 score values, 2022–2026
  expected. A reviewed merge of the request triggers the rehearsal on main;
  a pull request does not read the private source through this workflow.
  Counts from current CDB may drift and are reported separately from the
  historical baseline. Nothing is published or committed by the restore path.
- Reuse the guarded stage → local write → full before/after readback importer
  with score fields enabled. Match IDs, player names and cell values never
  go to CI logs, summary, artifacts or Git. No provider calls; no remote write.
- Rollback: for this dry-run, remove/revert the request and discard runner files;
  canonical CDB remains unchanged. To authorize a later write, first review the
  dry-run and provide a separate explicit request with exact counts and years.
  That change must retain the global writer lock, a fresh checksum-verified
  private prewrite backup of current affected partitions plus both manifests,
  manifest CAS, and independent remote readback. Restore only that **current**
  prewrite backup and manifests under the lock after a write failure; the
  24 Nov source backup must never replace today's CDB.
- Local validation: 92 targeted tests passed (checksum/inventory rejection,
  score-only NULL restoration, orientation, conflicts, private workflow routing,
  and real stage/local write/complete readback on synthetic Parquet). See
  the exact PR checks for the full backend suite. The real private dry-run has
  not yet executed.

### Review follow-up

- Pin the original prewrite bundle digest from run 45490719990, job 138787994556
  at 21:25:35 UTC (before the dedup write). Verify the annual manifest and
  six affected partitions against that bundle. Replay the unchanged dedup
  planner from the original run on those trusted partitions and compare the
  full plan with the supplied stage: replacing both stage and its nearby
  checksums cannot pass the independent replay.
- Fail explicitly if a default manual legacy dispatch encounters the C-040
  request. Explicit ITF modes are unchanged.
- Verify game/set totals and finished-match winners on touched complete score
  groups after local rehearsal. Report only aggregate violations and fail on
  any violation. 99 focused tests pass, including coherently replaced evidence
  and a conflicting total/winner; hosted checks rerun for this revision.
