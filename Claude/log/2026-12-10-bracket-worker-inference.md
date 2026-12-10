# 2026-12-10 Pavúk: worker predikcie (#2202 bod 7)

Meranie (Match Status behy 2026-12-10): 19:50–21:10 SEČ každý beh 4/4 `fallback_unavailable`, 0 nových predikcií;
po deployi ~21:40 0 chýb, 2–3 predikcie/beh, stop `preparation_deadline` (2 s). Pred zmenou: 48/52 kandidátov odložených (pair_limit 4).
Príčina výpadku nebola v reporte viditeľná (výnimka sa logovala len do App Insights).

Zmena (api/function_app.py, len worker pavúka):
- limit párov 4 → 10, prípravné okno 2 s → 5 s; limit workera 17 s ostáva.
- `prediction_diagnostics.inference_errors` = počty podľa typu chyby (ComparatorIndexError s dôvodom).
- systémová chyba indexu (mismatch/metadata/schema/no such table/unable to open) → stop `index_unavailable` po prvom páre, bez pálenia ďalších slotov.
Testy: test_bracket_prediction_worker_contract 40 passed (nový test systémovej chyby); -k "bracket or worker or match_status" 440 passed.
Riziko: dlhší beh workera max o ~3 s (stále pod 17 s strážou). Bez platených API, bez zápisu do CDB. Návrat: revert.
Ďalej: ak `inference_errors` ukáže mismatch po data deployi → bod 5 (COMPARATOR_DEGRADED) má rovnakú príčinu.
