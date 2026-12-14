# Compact serving JSON (#2300)

The morning writer and deploy packager now encode the same complete feed as compact UTF-8 JSON. Deploy also accepts the legacy indented private bundle by preparing a separate serving file after checksum verification. Both candidate and enriched serving bytes must fit the existing 32 MiB limit. Replacement of the serving file follows successful validation during packaging.

Offline regression coverage exercises morning publication and deploy-only packaging at 33,554,432 bytes and one byte over, including multibyte text, legacy formatting and growth after enrichment. The deploy fixture checks the previous target and downloaded bytes on rejection. Existing issuance, ledger restoration and entitlement tests also pass.

Continued growth of the underlying results can eventually exhaust compact space. Revert this commit to restore the former writers. The old reader accepts valid compact JSON. Live dated offer and separate stored SG verification remain pending.

The follow-up replaces a writer-name assertion with an offline exercise of the packaging entry point and release lookup. A missing tag or candidate now stops before package cleanup or cache creation. The first empty package requires an explicit bootstrap flag and an unauthenticated offline invocation. The workflow credential and bootstrap checks remain covered. The four refusal scenarios preserve the prior package byte for byte.

Package preparation now stages the feed, comparator outputs, bracket presentation, confirmed aces sidecar and refreshed web asset directories outside the destination. Installation runs after final serving validation. A move failure restores previous managed outputs. Boundary tests compare all package filenames and bytes on both rejection paths and verify successful replacement, stale companion cleanup and preservation of unrelated files. Offline testing passed 177 related tests plus the install-failure regression and two comparator contract tests. Revert the staging commit to restore the previous packaging order.
