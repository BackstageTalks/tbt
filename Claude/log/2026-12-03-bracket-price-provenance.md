# 2026-12-03 – Pavúk: yield len z ceny s overeným časom zdroja

**Zmena:** `_fixture_price` (api/tbt/services/bracket.py) už neberie `captured_at` (čas requestu) ako čas ceny. Trhová cena sa použije iba s `odds_price_at` od zdroja, ktorý je ≤ cutoff a najviac 6 h starý (`BRACKET_MARKET_PRICE_MAX_AGE`). Archívne ceny z `market_publications` (vydané tipy) ostávajú samostatným zdrojom bez zmeny. Následná oprava blokátora z review #2042 (zlúčené z 45233af8).
**Testy:** `PYTHONPATH=api pytest tests/test_bracket_prediction_tracking.py tests/test_bracket_discovery.py` → 69 passed, 5 failed (rovnakých 5 zlyháva aj na main b6fbeabf – lokálne chýba Azure prostredie). Nový parametrizovaný test: chýbajúci / iba captured_at / starší ako 6 h / po cutoffe → bez kurzu a bez `player_prices`.
**Riziko:** menej ocenených tipov v pavúku (fail closed). KPI, ranný job, vydané tipy, champion bez zmeny.
**Rollback:** revert tohto PR.
