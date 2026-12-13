# 2026-12-13 – Legacy skóre do CDB cez chránený importér (#2261)

**Zmena:** nový zdroj `historic_score` v `cdb-staged-stats-import.yml` (tag `blinq-legacy-score-*`, asset `legacy-score-batch.json`, schéma `legacy_score_v1`) a validátor `scripts/cdb_legacy_score_batch.py`: SHA pin, pin ročných partícií, len 17 SCORE_FIELDS, celé čísla, konzistencia setov/gemov a víťazov setov.

**Testy:** `tests/test_cdb_legacy_score_batch.py` + existujúce testy importéra (writer lock, workflow coverage, ITF, Matchstat, TennisAPI). Lokálny stage nad snapshotom: 11 573 zápasov / 188 562 hodnôt, 0 invalid/missing/nothing_new.

**Riziko:** zápis len NULL-only do 17 score polí; existujúce poistky (dry-run ID, globálny zámok, nemenná záloha, spätné čítanie, druhý beh 0).

**Návrat:** obnova z releasu `blinq-cdb-staged-stats-prewrite-<run>`; kód: revert tejto PR.
- Validátor overuje aj zlúčenie s existujúcim skóre v CDB (pripomienka Codex review).
