# 2026-12-06 — Sackmann CSV import

Owner scope in #2169. Use existing CDB player and match IDs, singles 2016–2026,
and fill NULL cells only. The import belongs to post-match history. No model,
champion, KPI, collection, or cron changes.

Source is Jeff Sackmann / Tennis Abstract, CC BY-NC-SA 4.0. The official ATP and
WTA repository endpoints were unavailable. The pinned archival mirror
`83733587353df8a41f2fd4f516147d5aa83f5a8d` has the uploaded WTA files bit for bit.
Verified Git blob IDs and SHA-256 independently for 55 match CSVs, both player
tables, and four attribution documents. The committed SHA-256 inventory rejects
modified working-tree bytes even when checkout HEAD remains unchanged.

Offline source check: 30,590 WTA pilot rows, 553 identical duplicate rows,
30,037 unique matches and zero conflicting native keys. Of these, 28,196 have
valid stats and a complete score. This is source validation. The available local
2026 CDB partition is older than the current canonical release.

The draft routes publication through the existing guarded bundle and exact
partition writers. Each season uses a fresh snapshot, immutable stage and
backup, the global writer lock, a manifest CAS, independent remote readback,
and a full second stage with zero additions. The committed external_ids
sidecar participates in the same manifest transaction. Verified aggregate
season counts are posted to #2169. Main dispatch defaults to dry-run. A write
requires the reviewed main revision and a fresh pilot passing >=80% matched
and <1% conflict matches before publishing any season.

Targeted tests cover exact counts, identity, score and date orientation,
duplicates, tampered sources, idempotence, writer lock, a failed pilot, and
a moved manifest. The real pilot, live write and live readback are pending.
Do not activate before exact-revision CI and Claude review in #2169. The
existing guarded release publication rolls back interrupted swaps. Retain the
immutable prewrite backup and manifests if independent readback fails. Any
restore must use the existing protected recovery path and a fresh CAS.
