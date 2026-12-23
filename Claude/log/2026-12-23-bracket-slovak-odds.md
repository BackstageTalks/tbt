# Pavúk: slovenské kurzy a jasnejšie prepínače

**Zmena:** Predikcie v pavúku bez kurzu dostanú najprv kurz na víťaza z uložených slovenských kurzov (Niké, Tipsport, Fortuna), až potom sa skúša PropLine. Oba kurzy zápasu sú od jednej kancelárie, tej s lepším kurzom na nášho hráča. Číta sa posledný súkromný zber, nové volanie PulseScore nevzniká. Kurz starší ako šesť hodín sa nepoužije a už uložený kurz sa neprepisuje.

V Admin → Zobrazenie popis „Analýza v pavúku“ hovorí, že zapína aj predikcie. „Kurzy a Yield“ sú pri vypnutej analýze sivé s vysvetlením. Práva levelov sa nemenia.

**Testy:** `tests/test_bracket_prediction_tracking.py`, `tests/test_bracket_financials_2239.py`, `tests/test_admin_level_access.py`.

**Riziko:** Bez prístupu k uloženým kurzom krok pokračuje len s PropLine a do logu zapíše dôvod.

**Rollback:** revert tohto PR; uložené kurzy ostávajú platné.
