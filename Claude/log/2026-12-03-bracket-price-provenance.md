# 2026-12-03 – Pavúk: yield len z ceny s overeným časom zdroja

**Zmena:** `_fixture_price` (api/tbt/services/bracket.py) už neberie `captured_at` (čas requestu) ako čas ceny. Trhová cena sa použije iba s `odds_price_at` od zdroja, ktorý je ≤ cutoff a najviac 6 h starý (`BRACKET_MARKET_PRICE_MAX_AGE`). Archívne ceny z `market_publications` (vydané tipy) ostávajú samostatným zdrojom bez zmeny. Následná oprava blokátora z review #2042 (zlúčené z 45233af8).
**Testy:** `PYTHONPATH=api pytest tests/test_bracket_prediction_tracking.py tests/test_bracket_discovery.py` → 69 passed, 5 failed (rovnakých 5 zlyháva aj na main b6fbeabf – lokálne chýba Azure prostredie). Nový parametrizovaný test: chýbajúci / iba captured_at / starší ako 6 h / po cutoffe → bez kurzu a bez `player_prices`.
**Riziko:** menej ocenených tipov v pavúku (fail closed). KPI, ranný job, vydané tipy, champion bez zmeny.
**Rollback:** revert tohto PR.

**Doplnok (review 6f9968d0):** pár kurzov musí mať oba zdrojové časy (`odds_price_at` najstarší, nový `odds_price_latest_at` najnovší) ≤ cutoff a ≥ cutoff − 6 h. `player_prices` a `prematch_quote` len zo spoločného pozorovania jedného trhu. `prediction_price` (retry kotácia) vyžaduje rovnaké okno voči min(čas získania, štart); legacy kotácie bez zdrojových časov ostávajú uložené, ale do yieldu nevstupujú (nič sa neprepisuje). Retry z PropLine ukladá časy z `updated_at`/`last_seen_at` bookmakera. Testy: s nainštalovanými azure/httpx 718 passed, 1 skipped (bracket + market_selection + match_winner_quote).

**Doplnok 2 (review ce118c05):** retry skript pred priradením/`added`/uložením použije tú istú kontrolu `_source_window`; bez platného času 0 zápisov (`no_verified_source_time`). Uloženú kotáciu neprepisuje a tip s kotáciou už nedopytuje. Verejný výstup ukáže `player_prices` len ak ten istý pár ocenil aj tip; inak iba samostatný kurz tipu. `web/bracket.js`: pri existujúcej predikcii žiadne doplnenie z iných zdrojov. Testy: 907 passed; 1 fail mimo rozsahu (chýba pyarrow lokálne).

**Doplnok 3 (review 745bb6dc):** verejný pár iba z uloženej kotácie, ktorá sama ocenila tip; vydaný/archívny kurz vždy samostatne (test cez `public_brackets` s rovnakou hodnotou). Retry report: `retained_unverified` oddelené od `previously_priced`.
