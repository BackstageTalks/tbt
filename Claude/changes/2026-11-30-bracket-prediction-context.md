# Bracket prediction context and observable eligibility

Base main: `c8308468c5ae745c3ccc21d47d2a16a86d7cb706`.

The existing automatic worker `46327304039`, job `141548958246`, completed its HTTP step at 00:10:40–00:10:45 UTC on 30 November 2026. Discovery matched 65 of 79 future targets from 183 observed events using four provider requests. Persistence and independent readback succeeded, but inference attempts and stored predictions were both zero. The five-second HTTP step excludes the global 17-second inference deadline as the cause of this run; the old aggregate response did not distinguish missing context from the local preparation deadline.

The raw bracket context gate requires explicit provider format and a narrow category label set. The canonical prediction feed already retains normalized tour, surface, format and format provenance, including ITF fixtures. The new forecast-only resolver can reuse that existing context after binding it to the live event, edition and player pair. It validates declared edition/season/tournament identifiers, rejects conflicting live metadata, unsupported formats and contradictory normalized copies, and revalidates inferred format provenance through the existing canonical rules. It adds no default format and changes no model parameter.

Strict analysis metadata remains unchanged. Existing published-offer probability precedence, pre-start gates, immutable forecasts, storage receipt verification and settlement rules are retained. New forecast records also freeze their context provenance. Worker diagnostics distinguish eligibility/context failures, actual comparator attempts, rejected outputs and unchanged four-pair/two-second/17-second limits.

An aggregate-only PR check reads the checksum-verified canonical feed through GitHub release reads. It prints only known field shapes and category/context counts; it does not expose player/event identifiers, call tennis providers, run model inference, write Azure storage or modify CDB.

The tennis-playing chickens loading image, frontend assets, existing KPI calculations, serving model, issued-pick cohorts and scheduler are unchanged. Final completion requires exact deployed marker `frozen_tracking_v2_context` and a normal automatic worker with verified persisted predictions; a successful test or deployment alone does not satisfy that gate.
