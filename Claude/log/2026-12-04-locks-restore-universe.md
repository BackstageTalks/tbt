# 2026-12-04 – LOCKS (ACCA, kľúč prime): obnovený rozsah všetkých úrovní

**Zmena:** `select_market_sections` už neobmedzuje LOCKS na hlavný okruh ATP/WTA. Obmedzenie pridal #1753 (e819773b, 22. 11.) s mylným komentárom, že ide o „pôvodný rozsah“; pred #1753 LOCKS nemali žiadny filter úrovne. Mimo sezóny hlavného okruhu (od 22. 11.) boli preto LOCKS prázdne, hoci vlastník ich zastaviť nežiadal. Cenová politika (< 1,50), pravdepodobnosť, hĺbka dát a ostatné brány sa nemenia.
**Dôkaz:** ledger 830594818 (SHA e485279…): LOCKS publikované 30/deň do 21. 11., potom 0. Historická úspešnosť LOCKS: ITF 86,6 % (n=900, Wilson 84,2–88,6), Challenger 83,1 % (n=396, 79,1–86,5), WTA 125 86,8 % (n=106, 79,0–92,0), ATP 86,4 %, WTA 80,7 %. Replay dnešného feedu (4. 12., SHA e34b5359…, 28 Challenger + 8 WTA 125): main 0 LOCKS → oprava 6 LOCKS, TOP 5 bez zmeny.
**Testy:** upravený `test_expanded_tour_categories_generate_top_value_and_acca`, nový `test_locks_not_empty_off_season_with_only_lower_divisions`; výberové testy 768 passed; celá sada 6947 passed, 3 failed (Firestore, padajú rovnako na main – lokálne prostredie).
**Riziko:** viac LOCKS na nižších úrovniach; historicky ich úspešnosť bola rovnaká ako na hlavnom okruhu. Model, champion, KPI ani admin nastavenia sa nemenia.
**Rollback:** revert tohto PR.
