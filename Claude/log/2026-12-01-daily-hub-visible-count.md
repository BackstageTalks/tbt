# 2026-12-01 · #2019 lišta Dnešné predikcie (PR 1/2)

- Ikona rozbalenia odstránená z hornej lišty; „Zobraziť viac / menej“ je textové tlačidlo pod zoznamom, iba ak rozbalenie pridá ďalšie **odomknuté** riadky (už nie upsell spúšťač).
- Odznak počtu pri kategórii = počet skutočne vykreslených odomknutých riadkov (level, admin náhľad, filtre, zbalený/rozbalený stav). Nový `dailyHubRenderLayout` je spoločný zdroj pre vykreslenie aj odznak; `ent.total`, sloty a zamknuté riadky sa nerátajú. Pri 0 a zamknutej kategórii sa skryje.
- Šípka posunu kategórií bez zmeny (už sa zobrazuje iba pri pretečení).
- Bez zmeny KPI, loadera, poradia, výberu, viditeľnosti a zverejňovania predikcií.
- Testy: nový `tests/browser_daily_hub_visible_count_2019.py` (320/390/1440, PRO 1 z 5, plný prístup 10→14); upravené očakávania v `browser_access_odds.py` (ELITE 1/3, LEGEND 10) a `test_daily_hub_v6544.py`.
