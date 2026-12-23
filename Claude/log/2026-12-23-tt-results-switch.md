# Výsledky TT: vlastný prepínač pre každý level

**Zmena:** Admin → Zobrazenie má v poli histórie TT prepínač „Výsledky TT“. Zapisuje rovnaké pravidlo ako TT karty (`dashboard.tt_hub.tabs.results.plans`: `all` alebo `locked`), ktoré API už vynucuje. Voľba „Ako tenis“ je odstránená, ostali obdobia 24H až ALL. Level bez vlastnej hodnoty ukazuje a používa doterajšiu hodnotu z tenisu. Zmena histórie tenisu v Admine už históriu TT neposunie. API sa nemení.

**Testy:** `tests/test_tt_cards.py`, `tests/test_admin_level_access.py`, `tests/browser_tt_page.py` (320 až 1440 px), `scripts/split_admin.py`.

**Riziko:** Výsledky TT potrebujú pre level zapnuté aj „Stolný tenis“ a „Výsledky“; Admin na to upozorní.

**Rollback:** revert tohto PR, uložené nastavenia ostávajú platné.
