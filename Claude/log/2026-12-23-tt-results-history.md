# Vlastná história výsledkov pre stolný tenis

**Zmena:** Admin → Zobrazenie má pre každý level výber „História výsledkov TT“: Ako tenis, 24H, 48H, 3D, 7D, 14D, 30D, ALL. Ukladá sa do `dashboard.tt_hub.history`. API podľa toho oreže výsledky TT, výber období a KPI na stránke TT sa riadia rovnakou hodnotou. Level bez vlastnej hodnoty sa riadi tenisom, takže po nasadení sa nič nezmení. História tenisu sa nemení.

**Testy:** `tests/test_tt_cards.py`, `tests/browser_tt_page.py` (320 až 1440 px).

**Riziko:** Výsledky musia byť pre level zapnuté, inak história nič neodomkne. 24H znamená aktuálny stávkový deň 06:00–06:00, rovnako ako pri tenise.

**Rollback:** v Admine vrátiť všetky levely na „Ako tenis“ a publikovať, potom revert. Staršie API nové pole `history` pri publikovaní odmietne; po vrátení všetkých levelov sa z nastavení odstráni.
