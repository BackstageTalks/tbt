# Raptor automatic ACE/DF import

Owner follow-up after #2547. The main-branch nightly harvest now invokes a separate private archive importer after a successful main/B history check, including an idle no-new-data result for archive retries. The check-only path and manual provider collector never invoke it. TDA keeps its failure signal. The importer can also run independently on main without calling a tennis provider.

Both CDB player IDs must map one-to-one to Raptor IDs with full names and a different completed corroborating match for each player. Require a unique oriented match, exact sets and winner, a matching circuit, tier, locality, surface, year, qualifying stage and a date within one day. Confirm the canonical tournament ID with at least two other matches in the same event window. Reject conflicting edition IDs. When edition IDs are absent, this relies on the independent draw evidence. Qualifying semifinal to first round additionally requires two peers with the same mapping and an exact qualifying final. Missing sets, ambiguous evidence, derived statistics and conflicting values remain quarantined. Strict historical replay with an externally supplied registry remains available separately.

Only the four integer ace and double fault counts may enter the new schema, only for missing values. Use the existing immutable private batch, year digest pins, guarded dry-run and exact SHA-bound write, global writer lock, prewrite backup, manifest compare-and-swap, readback and repeat-stage verification. An empty batch dispatches nothing. No new cron or provider credits.

## Offline evidence

116 targeted tests passed including workflow dispatch mocks, contradictory evidence, repeat application, tag binding and writer coverage. The 176 archived blobs from 18–21 December against current 2024–26 partitions (2026 SHA256 e71dc90e1cdbbe58bd99f8f70c31b8c60954bf3dfe1b728bcea1c7bcf9ef1bd3) proposed one WTA match and four fields, no ATP additions. Replaying after applying the proposed values in memory yielded zero. Production evidence must come from the separate guarded writer.

## Risk and rollback

Different naming conventions or incomplete evidence can suppress valid candidates. Disable the reusable import call or revert this change to stop future batches. Preserve private archives. For persisted data use the exact writer run's verified prewrite backup, reconcile any later changes under the canonical writer lock and verify readback. Never restore an older partition over intervening updates.
