# 2026-12-06 — Sackmann CSV staged import, phase A

Owner scope (#2169): existing canonical player/match IDs, singles 2016–2026,
no new DB, no matches created, only NULL supplementation. Original Jeff Sackmann
ATP/WTA repository endpoints returned 404 in the connected runtime. The pinned
archival mirror has the exact uploaded WTA 2025/2026 bytes (two owner files
checked by SHA-256 and Git blob SHA). All 55 season match CSVs and both player
tables are SHA-256 inventoried from the immutable mirror commit; attribution
and CC BY-NC-SA 4.0 retained in the private evidence.

This draft adds strict duplicate handling, name + DOB player matching, a
private proposed external_ids sidecar, bounded tournament-start window and
complete winner-oriented score checks, typed registry counts/rates, conflict
group blocking, and a private read-only dry-run with the existing local exact
stats writer. It preserves current CDB IDs and schema outside stats_json.

Tests: synthetic deduplication, conflict, count/ratio, orientation, date,
ambiguous identity, retirement and second-run checks, plus existing global
writer lock tests. CI and real private pilot have not yet been verified.
No production publication or source-rights redistribution clearance asserted.

Risks: missing independently verified DOB or full CDB score can reduce coverage
below 80%. Existing verified mapping sidecar must be available and checked
against canonical IDs. No name-only fallback. Public outputs aggregate only.
This phase deliberately cannot publish to canonical CDB. Follow-up in this
same PR must wire verified immutable stages and external_ids promotion into
existing guarded staged stats import, with one lock, immutable backup,
per-season CAS, independent remote readback, and sequential continuation.
Do not activate before real pilot gate, exact-head green CI, Claude review
and owner's exact revision approval. No model/champion/KPI/cron changes.
Rollback: discard draft; no live changes or canonical map promotion.
