# Bounded TennisAPI denominator collection

The verified 2023 sample staged 60 NULL-only ATP/WTA fields from 24
attempts (Action 47665300364). Allow up to 96 attempts per fresh manual run
only for the proven 2023 cohort during the December 6 campaign, retaining the
default 24 for other cohorts. The private usage ledger and complete serialized
manual-run inventory govern the campaign ceiling of 1,000, covering its
existing run. Prior unclear or failed executions conservatively reserve their
full tranche. No scheduler, model, quota clock, shared limiter, reserve,
canonical data or importer change.

The collector skips known identical TennisAPI statistics responses from any
workflow for 24 hours and from its own campaign throughout that campaign.
Each ATP/WTA cohort pauses on six consecutive misses in larger runs; a
productive cohort can continue. Exact identities, validation controls,
private digest-pinned V1 staging and readback remain unchanged. A productive
2023 scale run also retains the exact pinned 2023 partition in the same private
immutable release. Its pin is checked both before upload and against an
independent download. No separate baseline release and none on a zero-yield run.

Tests: 52 targeted offline tests passed (collector, denominator parser,
private ledger, and archive verification). The read-only GitHub inventory
filter returned the expected prior campaign run. No paid calls, manual
dispatch, CDB write or production verification were performed by this change.

Risk: lagging or missing private receipts can reduce the available allowance
or stop a run; deduplication can only use committed ledger evidence, not
another workflow's currently in-flight responses. A shard with more than
24 accepted rows needs the separately reviewed compatible importer before
publication is attempted. Do not spend on a larger tranche until that
import path is ready. Rollback: stop manual scale-up dispatches and revert
this change through a reviewed PR; retain private source batches and usage
evidence. The global provider safeguards and canonical writer are unaffected.
