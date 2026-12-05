# Generator for the 24.11 dedup restore input (code only, no data)

- `scripts/gen_dedup_restore_input.py PRE_DIR POST_DIR OUT.jsonl.gz DEDUP_STAGE.jsonl` builds NULL-only staged-stats input from the verified prewrite backup for keepers of the 2026-11-24 dedup (run 45490719990).
- Orientation proven by player ids or normalized names (ambiguous → skip). Only importer-ALLOWED + score fields. A field is offered only if its whole conflict_family is absent on the keeper. Conflicting duplicate sources are dropped.
- Local result against CDB dd6e7b43: 674 matches / 7,894 values (score-derived). All 674 checked: sets won agree with the stored winner, total = p1 + p2 games: 0 inconsistencies. Return-win values (~16.4k) are 1 − opponent serve win and already derivable; 322 flipped pairs already hold their values under swapped keys.
- Data is NOT committed here (public repo). The input must be generated on a runner from private tbt-data sources and fed to cdb-staged-stats-import.yml. See the follow-up PR.
- Rollback: delete the script; it writes nothing by itself.
