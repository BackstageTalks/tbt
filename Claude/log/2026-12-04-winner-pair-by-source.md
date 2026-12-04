# 2026-12-04 – Kurzy na víťaza: pár iba z jednej kancelárie, nezahadzovať úplné páry (#2022)

**Zmena:** `_extract_legacy_winner` (api/tbt/services/market_selection.py) zoskupí kurzy podľa `sourceId` a použije prvú kanceláriu (v poradí odpovede), ktorá sama ocenila obe strany. Predtým sa bral prvý kurz pre každú stranu bez ohľadu na zdroj. Pri viacerých kanceláriách v jednej odpovedi tak vznikol pár A/B, ktorý kontrola správne odmietla ako `SOURCE_CONFLICT`, a úplný pár A/A ďalej v odpovedi sa zahodil. Zaplatená požiadavka bez použiteľného kurzu. Miešanie zdrojov ostáva zakázané; ak úplný pár z jednej kancelárie neexistuje, odmietnutie je ako predtým. Natívne trhy TennisAPI (vždy 2 strany jedného zdroja) sa nemenia.
**Rozsah dôkazu:** chyba je preukázaná v kóde a testom pre formát s viacerými kanceláriami v jednom trhu. Či vysvetľuje práve 25/25 `source_conflict` z 3. 12., potvrdia až surové odpovede (nie sú uložené).
**Testy:** `test_multi_source_response_uses_complete_single_source_pair`, `test_only_cross_source_sides_still_rejected_as_conflict`; testy kurzov 264 + 35 passed; celá sada 7002 passed, 3 failed (Firestore, padajú rovnako na main).
**Riziko:** viac prijatých kurzov len tam, kde existuje úplný pár jednej kancelárie. Výber TOP/VALUE, KPI ani počet požiadaviek sa nemenia.
**Rollback:** revert tohto PR.
