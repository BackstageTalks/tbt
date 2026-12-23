# BlinQ: čitateľnosť Výsledkov, Telegram popisy a kvalifikácia

- Nadväzuje na #2430, #2464 a #2270. V členských Výsledkoch majú názvy filtrov a menšie titulky KPI 11 CSS px a čitateľnejší svetlý zelený odtieň. Nulová vzorka kurzov zobrazí pomlčku s preloženým dôvodom vo všetkých šiestich jazykoch; výpočet a zvyšné zobrazenia sa nemenia.
- Dve presne rozpoznané pôvodné Telegram vety sa upravia iba vo verejnom zobrazení. Bronze/Gold preberajú existujúce mapovanie a používajú sa iba pri zodpovedajúcej nastavenej úrovni. Pri inej úrovni sa presne rozpoznaná veta zobrazí bez názvu levelu. Vlastný popis, uložená konfigurácia, odkazy a kontrola prístupu zostávajú rovnaké.
- Jediná kvalifikačná fáza zobrazí lokalizovaný nadpis a počet iba raz; existujúce karty vypĺňajú plochu v mriežke, na malom mobile jeden stĺpec. Poznámka o neúplnom žrebe ostáva. Viackolový pavúk, jeho zameranie, prepínače a explicitné prepojenia sa nemenia.

## Overenie

- Základ: `e5d52efa5f1b884a2a8ec79dd6fdb71a6e4e3ab8`. `tests/browser_visual_polish_20261221.py`: Chromium offline, Výsledky 320/390/600/900/1100/1363/1440 CSS px, preklady SK/CZ/EN/DE/PL/HU, bez pretečenia a kolízií. Telegram: presná copy, nedotknutý vlastný text, odkazy a zamknutie. Kvalifikácia a riadny pavúk 390/1440 px, pred/po syntetické dáta.
- `node --test tests/test_bracket_geometry.cjs tests/test_bracket_predictions_ui.cjs`: 23/23, JS syntax a Python kompilácia prešli. Produkčné overenie sa nerobilo.
- [Mobil pred/po](../../docs/evidence/2026-12-21-visual-audit/mobile-390.webp) a [desktop pred/po](../../docs/evidence/2026-12-21-visual-audit/desktop-1440.webp).

## Riziko a návrat

Prezentácia; bez zmeny API, modelu, výpočtov KPI, oprávnení alebo uložených údajov. Pri regresii vrátiť tento PR. Bez nasadenia.
