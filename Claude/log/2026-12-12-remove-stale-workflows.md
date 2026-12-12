# Odstránenie starých jednorazových workflowov

- Zmena: zmazaných 13 workflowov bez behu 2+ týždne, bez plánu a bez odkazov v repe: loss-review, wta-season-manifest-repair, cdb-restore-missing-2022-2023, cdb-2026-lossless-restore, tennisapi-pace-readback, telegram-format-resend, blinq-uploaded-2025-26-clock-bridge-probe, tennisapi-bulk-cdb-yield-readonly, cdb-2026-four-native-id-repair, live-frontend-transport-audit, itf-stats-probe-readonly, extra-endpoint-probe-readonly, player-identity-crosswalk.
- Test: `git grep` na názvy súborov – žiadne odkazy; CI `checks`.
- Riziko: nízke, išlo o jednorazové audity/probe/opravy; žiadny plánovaný job.
- Rollback: revert tohto PR.
