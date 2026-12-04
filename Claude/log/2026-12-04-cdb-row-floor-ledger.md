# 2026-12-04 – CDB: hranica počtu riadkov z ledgeru namiesto 993 759 (C-031 B, #2065)

**Zmena:** Nový `scripts/cdb_row_floor.py` + `scripts/cdb_row_count_ledger.json`. Hranica = `rows_after` posledného záznamu s dôkazom; záznam s `delta` musí sedieť (`rows_before + delta = rows_after`) a byť chronologický. Prvý schválený pokles: deduplikácia 24. 11. (run 45490719990) 1 010 952 → 974 177. Štyri workflowy (`cdb-service-pairwise-guarded`, `cdb-service-complement-audit`, `cdb-service-complement-write`, `verify-usopen-serve-sidecar`) volajú `cdb_row_floor.check(...)` namiesto `>= 993759`.
**Dôkaz:** identitná rekonciliácia deduplikácie (prewrite vs. aktuálny CDB `dd6e7b43`): 36 775 odstránených = plán, 0 neplánovaných strát, 7 746/7 746 presunutých hodnôt (#2065 komentár 7410238366).
**Testy:** `tests/test_cdb_row_floor.py` 5 passed; testy dotýkajúce sa workflowov (100 súborov) 1213 passed.
**Riziko:** ďalší schválený pokles počtu treba zapísať do ledgeru s dôkazom, inak workflow zlyhá (fail-closed). Ochrana sa neoslabuje: neplánovaný pokles pod 974 177 stále padne.
**Rollback:** revert tohto PR.
