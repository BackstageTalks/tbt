# Bracket fixture discovery and settlement coverage

Base main: `b397961825cb5bb0f95c5276ff6c4af4d204f045`.

## Observed production gap

The first regular worker after the verified bracket deployment (run `46323703796`, 2026-11-29 23:30 UTC) reported eight terminal issued picks, zero provider requests, 79 unresolved draw rows and zero prediction attempts. This was not proof that the upcoming matches had started: Bratislava was already on calendar day 30 November, while the issued-pick scanner still used the previous betting day. Generic upcoming rows do not belong to that scanner's published-pick cohort, so the bracket could receive no event evidence even when future fixtures existed.

## Correction

- Share complete fresh responses already fetched by the status/prestart scanner with the separate bracket observation collector. Identical reuse preserves the first receipt; conflicting event payloads are quarantined for that collector's lifetime.
- Independently discover missing bracket fixtures and pending archived prediction results through the existing provider client and shared quota. A pass uses at most one calendar and two category lookups, with a deadline/request check before every call. Persisted day/category cursors rotate coverage beyond the first categories.
- Preserve the 24-request worker cap and 17-second inference window. Start optional discovery/cup requests only while four seconds for a provider request and two seconds for inference remain.
- Keep actual provider event, edition and player identities, immutable forecasts, conservative persistence receipts and existing settlement validation. The discovery path does not infer event data from finished results or synthesize predictions for historical matches.
- Mark the deployed backend as `frozen_tracking_v2_discovery`, so readback cannot accidentally accept the earlier backend without discovery.

## Regression coverage and protected behavior

Offline integration covers the real scan → discovery → build → inference → save → independent readback chain with eight terminal issued picks and 79 generic future fixtures. It requires a real persisted bracket prediction while the original tracked/status cohort stays unchanged. Additional cases cover prestart response reuse, archived pending targets, midnight, cursor rotation, incomplete/conflicting events, quota exhaustion and exact time/request boundaries.

The tennis-playing chickens loading image and existing Results, daily prediction and admin KPI formulas are explicitly preserved. This correction does not edit web assets, model parameters, odds, published offers, CDB or the existing scheduler. Provider discovery remains inside the already governed worker, not a new polling process.
