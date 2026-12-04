# 2026-12-04 – Index komparátora: zachovať hlavičku feature_state (#2061)

**Zmena:** `build_comparator_index` ukladá do metadát `feature_state_header` (všetky kľúče `feature_state` okrem tabuliek `players`/`h2h`/`surface_h2h`, t. j. `independent_serve_return`, `independent_direct_rates`, `point_weighted_quality`, `quality_baselines`). `load_pair_artifact` ich vráti, takže `FeatureBuilder.from_state` dostane rovnaký stav ako z plného artefaktu. `INDEX_SCHEMA` 3 → 4; starý index fail-closed (`unsupported_index_schema`) – index sa generuje pri deployi zo snapshotu.
**Testy:** nový round-trip test (ATP+WTA baselines, flagy) – na main padá, s opravou prechádza; `tests/test_comparator_index.py` + `test_comparator_runtime.py` 12 passed. Paritný gate v CI sa neobchádza.
**Riziko:** zmena serving pravdepodobností komparátora na úroveň plného artefaktu (oprava). Champion, tréning, KPI, ranný výber bez zmeny.
**Rollback:** revert PR (vyžaduje rebuild indexu pri deployi).
