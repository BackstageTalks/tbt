# Výsledky: menej práce servera pri každom zobrazení

- **Prečo:** záznam obrazovky vlastníka 23. 12. 2026: 3 dni sa načítali asi za 3 s, 7 dní asi za 3 s, 30 dní asi za 4 s. Čas teda určuje spoločný výpočet, nie dĺžka obdobia.
- **Kópie:** `results_archive` používa rovnaké rýchle kopírovanie ako `entitlements` (tie isté oddelené kópie, bez všeobecného `copy.deepcopy`).
- **Prenos:** odpoveď `/api/v1/results` už neobsahuje `prepared_publication` a `prepared_snapshot`. Web ich nečíta; vo feede, archíve a audite ostávajú.
- **Merané lokálne na skutočnom feede (1 000 výsledkov, bez čítania Azure):** 3 dni 0,96 → 0,61 s, 30 dní 1,14 → 0,80 s; 30 dní 14,3 → 9,4 MB pred kompresiou. Okrem dvoch vynechaných polí je výstup zhodný pre 1, 3, 7, 30 dní aj celú históriu vrátane `snapshot`.
- **Nemerané:** čas v produkcii, kde sa pridáva overenie prihlásenia a čítanie úložiska.
- **Testy:** nový test v `test_feed_bootstrap_results_paging_20261114.py`; celá sada v PR.
- **Bez zmeny:** prístupové práva, vylúčenia, vyhodnotenie, ROI, KPI, model. **Riziko:** nízke. **Návrat:** revert PR.
