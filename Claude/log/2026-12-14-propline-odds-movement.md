# 2026-12-14 – Pohyb kurzu z PropLine snímok do feedu

- Zmena: `api/tbt/services/propline_movement.py` (nové) + hook v `scripts/prepare_feed.py` po `_attach_player_assets`. Z privátnych 5-min snímok `research/propline-odds-snapshots/` (posledné 3 UTC dni) pripojí k nadchádzajúcim zápasom a výsledkom za 2 dni `market_movement` (1 PropLine event, 1 kniha – prednostne Pinnacle, len kurzy pred začiatkom, max 24 bodov) + `pick_open_odds/pick_latest_odds/pick_change_pct`. Web to už vykresľuje (`renderMatchMarketTrend`).
- Prečo: všetky uložené kurzy mali open == current, pohyb sa nikde neukladal.
- Testy: `tests/test_propline_movement.py` (3 passed); offline na produkčnom feede 2026-12-14: 26 súborov, 92 spárovaných, 89 s históriou, 55 s pohybom, +135 KB; `verify_presentation_feed.py` OK.
- Riziko: len prezentácia; neovplyvňuje picky, pravdepodobnosti, vydané kurzy ani KPI. Akákoľvek chyba → report s `error`, deploy pokračuje.
- Rollback: odstrániť 3 riadky hooku v `prepare_feed.py`.
- Doplnok: `market_movement`/`market_movement_report` pridané medzi prezentačné kľúče ignorované pri porovnaní s privátnym kandidátom (`prepare_prediction_publication.py`, `confirm_prediction_publication.py`), rovnako ako `player_assets`. Bez toho by deploy odmietol feed (CI `test_dry_morning_publication`).
- Review fixy (Codex #2349): stiahnuté kurzy (price=None) zrušia stranu; cutoff = najskorší z feed/PropLine/aktuálneho štartu; časy sú len prijatie snímky (`provider=propline_snapshot`, bez `source_updated_at`); séria aj pre sekčné riadky (TOP/VALUE/PRIME…) podľa event_id. Offline: 89 zápasov + 25 sekčných riadkov; testy 4 passed.
- Review fixy 2: plný `base` každej snímky ruší kurzy, ktoré v ňom chýbajú; kniha sa vyberá len z tých, čo majú body pred štartom. Testy 5 passed; offline 96 zápasov.
