# 2026-12-02 · #2019 pätička, jazyk, inštalácia, Telegram, štítok zápasu (PR 2/2)

- **Pätička:** stav BlinQ a čas aktualizácie ostávajú samostatnou skupinou (výpočet bez zmeny). Inštalácia a jazyk sú v jednom ovládacom riadku s rovnakou vizuálnou výškou (30 px obrys, dotyková plocha 44 px). Na mobile: stavový riadok hore, ovládače pod ním, bez zvislej deliacej čiary; jazyk drží pravý okraj aj bez inštalácie; dlhý preklad sa zalomí.
- **Jazyk:** kompaktné `SK ▾` na všetkých šírkach; natívny `<select>` (prístupný názov „Jazyk“, možnosti s celým názvom) prekrýva plochu. Odkazy `#footerLanguages` ostávajú v DOM (prepínanie ide cez ne), vizuálne skryté.
- **Inštalácia:** ikona stiahnutia, farby BlinQ. `blinq-install.js` mení iba text štítku; pravidlá zobrazenia (prompt, `appinstalled`, standalone) bez zmeny, skryté tlačidlo nenecháva medzeru.
- **Telegram:** kresba lietadielka posunutá o stred jej bounding boxu (`<g transform>`), tmavozelený gradient, tenký horný odlesk, krátky tieň; odstránená žiara. Odkazy, texty a levely bez zmeny.
- **Štítok zápasu (mobil):** rovnaká veľkosť písma, výška riadku, padding a rámik ako ATP/kolo/povrch; žltá ostáva. Logika stavov (`runtime_match_started`, overovanie času) bez zmeny.
- **Testy:** `tests/browser_footer_status_language_ux.py` (upravený na nové rozloženie; s/bez inštalácie, dlhý preklad, nainštalovaná appka, 320/390/1440), nový `tests/browser_telegram_status_label_2019.py`; `browser_android_install.py`, `browser_runtime_r43.py`, `browser_daily_hub_visible_count_2019.py`, `browser_access_odds.py`, `browser_preproduction_r61.py` PASS lokálne.
- **Riziko:** iba CSS/markup pätičky a ikon; žiadne KPI, loader, poradie, výber, viditeľnosť ani zverejňovanie.
- **Rollback:** revert commitu tohto PR.
