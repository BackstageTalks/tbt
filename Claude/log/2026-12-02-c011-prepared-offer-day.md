# C-011: prepared_offer_day – ponuka pripravená pred 06:00, čerstvá od 06:00:00

**Zmena (#1979):**
- `api/tbt/services/feed.py`: nové `prepared_offer_fresh`. `visible_feed` berie generáciu ako čerstvú pre deň `day` iba ak `prepared_offer_day == day` (striktne `YYYY-MM-DD`) a `generated_at` je v okne [day 05:00, day 06:00) Bratislava. `generated_at` sa neprepisuje; budúci čas (> now+5 min) ostáva stale; chýbajúce/neplatné pole → pôvodné pravidlá. Prepnutie dňa o 06:00 bez zmeny.
- `scripts/telegram_offer_publisher.py` `select_groups`: rovnaké pravidlo, inak `Wrong betting day`.
- `scripts/morning_clock.py`: výber ostáva 06:01 (`morning_selection_now`); `morning_publication_delay` čaká iba na not-before (predvolene 05:30, `TBT_MORNING_PUBLICATION_NOT_BEFORE`, ohraničené 05:00–05:59); `morning_selection_delay` = pôvodné čakanie na 06:01; `morning_odds_gate_delay` odviazaná 15-min brána kurzov.
- `scripts/pipeline.py`: skoré zverejnenie je **opt-in** `TBT_MORNING_EARLY_PUBLICATION=true` (predvolene vypnuté → správanie ako doteraz). V zapnutom režime: brána kurzov od not-before − 15 min, zverejnenie hneď po dokončení (≥ 05:30), kandidáti cielia na deň výberu a feed nesie `prepared_offer_day`.
- `web/app.js` `setupLiveRefresh`: jedno čítanie na hrane 06:00 Bratislava (+ ≤ 30 s jitter), znovu ozbrojené po ≤ 1 h (CET/CEST); rešpektuje admin, dialógy, vstupy a single-flight.

**Testy:** `tests/test_c011_prepared_offer_day.py` (CET, CEST, 29. 3., 25. 10.: 05:44 → 05:59 / 06:00:00 / 06:01; zápas 05:50; plán 06:20 vs. štart 05:57; neplatný deň; budúci čas; Telegram; not-before; brána kurzov), `tests/test_morning_clock.py`, `tests/test_frontend_runtime_contract.js` (hrana dňa v otvorenej appke, aj admin). Lokálne chýba `azure.core`, `google.api_core`, `pyarrow` – testy, ktoré ich potrebujú, sa lokálne nezbehli.

**Riziko:** pri zapnutom režime nie je overená cesta potvrdenia (`confirm_publication`, snapshot, issued authority, data.yml stale-guardy) pre generáciu pred 06:00 – preto opt-in a vypnuté. Prepínač nastavuje vlastník.

**Rollback:** revert PR; pri vypnutom prepínači je produkčné správanie nezmenené.
