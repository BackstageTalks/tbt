# PropLine overnight collection and independent read-back

Prepared on c45ccf4c. Keep the existing scheduler, shared pool, reserves,
writer and selection rules. No production dispatch, provider probe or CDB write.

* Harvest on 14–15 Dec UTC. Runs 49185994870, 49192690306, 49199439601,
  49430424433, 49439543212 and 49447988204 spent 400 calls each, 0 additions.
  One create-only private claim per UTC date after preflight, verified by blob
  SHA. Across accounts and reruns the first 40 attempts include failed HTTP
  requests. Attempt 41 requires at least one new cell from stage_additions
  against the current partition. The original locked publisher still rechecks.
  Offline replay of the first 40 archived successful player responses per
  opening run found 11 and 33 empty lists, 0 new fields and 0 full calls.
  Skipped ticks do not publish or commit a registry.
* Closeout 49171224890 and 49406454440. Respectively 351 and 53 attempts,
  including 350 and 52 stats requests. Replay retained 229/229 and 316/316
  future odds events and both full boards. No stats calls or CDB steps.
  Existing detail pass for missing props stays in closeout only, with up to 100
  events. Both replays reached 101 attempts with mocked details. Their actual
  extra quote yield is unknown. No duplicate B/M pass from open PR #2287.
* Evening archive. Runs 49403596848, 49169617952, 48657708350 and 48415491250
  each made one call and persisted 3,168,050 / 1,330,120 / 1,502,419 /
  2,176,172 bytes with 462 / 411 / 426 / 633 target milestone quotes.
  GitHub Contents omits inline base64 above 1 MiB. The prior check hashed
  empty bytes. Run 48884810214 passed at 677,616 bytes and 192 quotes.
  Independent path and blob reads matched for all five. Run 49031700875
  instead reached the account reserve before persistence. Use pooled_fetch
  with PROPL last, track HTTP attempts separately from accepted boards and
  GET the raw file independently. Both length and SHA-256 must match.

Python 3.12 offline tests passed, 193 tests and 4 subtests across test_propline*,
test_odds_snapshot and test_fortuna_aces_workflow. Includes a 3 MiB+ archive,
empty/truncated/corrupt reads, strict conflicts, a real zero as a new value,
40th-call failover, three ticks and a rerun. Workflow YAML parsed.

Risk. After a successful claim, runner loss pauses harvesting for that UTC day.
The existing canonical writer still targets 2026. Coordinate overlapping
closeout edits with #2287. Verify counts, bytes and CDB read-back on scheduled
runs after approval. Revert this PR to restore the prior jobs. Leave all
private archives, claims and canonical history intact.
