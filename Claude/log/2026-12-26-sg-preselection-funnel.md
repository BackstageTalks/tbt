The existing SG diagnostic started after projection candidate creation, so a zero
candidate count could not distinguish the approved ITF exclusion from missing
identity/format/baseline, unavailable discovered market board, inadequate player
history, rejected projection, or missing compatible market line. Add an
exclusive shared input and independent SETS/GAMES preselection funnel, board
presence flags, and explicit open/paused/Slovak-only mode. Preserve the existing
candidate/shadow/price/value/limit diagnostics. Missing counters remain null;
absence from a discovered board is not proof of no bookmaker offer. Public
diagnostics allowlist aggregate counts and mode flags only.

Offline: 52 focused tests passed. A comparison against the exact prior
sg_selection source across 243 synthetic combinations (mode, board, lines,
limit) found identical published/shadow/tier cards and prior report fields;
all new counts reconciled. The targeted source files match the pinned main
blobs. No API requests, model thresholds, selectors, publication policies,
canonical writes, or workflow/scheduler changes. The next natural run is still
needed to measure real exclusions and a real eligible SG publication.

Risk: diagnostic consumers receive a new additive nested key; legacy fields
never change. Reverting this PR restores the prior aggregate log without
changing the production model or data.
