# Turnajový pavúk: kurzy a Yield do Adminu + prepínač podľa levelu (#2239)
- Zmena: `/api/v1/brackets` odstráni všetky finančné kľúče (odds, player_prices, odds_kind, yield_*, match_winner_odds…) vrátane enrichmentu, pokiaľ level nemá explicitne zapnuté `dashboard.bracket_financials.plans`. Predvolene OFF pre všetky levely, bez dedenia, bez admin bypassu na bežnej trase. Nový read-only `GET /api/v1/admin/brackets` (admin guard, no-store) s units na zápas a Yield %. Admin → Reporty → Turnajový pavúk. Admin → Zobrazenie → level → prepínač „Turnajový pavúk – kurzy a Yield“. Frontend pavúka bez fallbacku kurzov z dennej ponuky.
- BEFORE: členský JSON aj DOM obsahovali Yield, tipy s kurzom a kurzy. AFTER: bez nich, kým admin nezapne level.
- Testy: `tests/test_bracket_financials_2239.py` (strip, 5 levelov default OFF, jeden level ON, trial/expired, admin 401/403/200, units +0.30/−1/—, Yield −35 %, nulový sample —), bracket pytest + node testy. Celá sada: rovnaké lokálne zlyhania pred/po (chýbajúci pyarrow).
- Riziko: nízke; bez zmien modelu, výpočtov, CDB, platených volaní. Žiaden level sa nezapína.
- Rollback: revert PR.
