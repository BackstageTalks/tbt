# Admin: jedna lišta, účty po 20, zbalené bannery a API

Rozhodnutie vlastníka z 22. 12. 2026 po prehliadke celého Admina. Nahrádza PR #2569 (prístup na TT) a #2571 (Model Lab); ich záznamy sú nižšie.

- **Lišta:** do 900 px mal Admin dve sady ikon (TT dvakrát) a rámik okolo pravej. Teraz má jeden rad ikon ako ostatné stránky.
- **Po nasadení:** stránka otvorená pred nasadením načítala nový panel k starému `app.js` a karty padali. Pri nesúlade verzie sa raz sama obnoví, pri opakovaní ponúkne tlačidlo.
- **API:** skryté tri nepoužívané API (AllSportsAPI2, Tennis Live, Tennis Predictions). Hlavný PropLine nemal meranie od 15. 12., lebo jeho klient hlavičky nehlásil; teraz ich hlási bez volania navyše. Nastavenie obnovy je zbalené.
- **Účty:** 20 na stranu, filter a hľadanie idú cez všetky a vrátia prvú stranu.
- **Bannery:** nastavenia Desktop a Mobil sú zbalené a po úprave ostanú otvorené.
- **Ponuka:** „TOP: núdzové doplnenie“ funguje (testy výberu aj prenosu prepínača), preto ostáva. Opravený je iba popis: minimum kurzu je 1,50, nie 1,40.
- **Bez zmeny na želanie vlastníka:** výpočet „Všetky“ v Mesačnom výkone, hranica LIVE workera, rebríček v Ponuke a texty Dashboardu.
- **Overenie (lokálne):** nový `tests/browser_admin_cleanup.py` (390 až 1440 px, jedna obnova bez slučky), všetky `browser_admin_*` a testy kvót prešli. Produkcia neoverená, čaká na nasadenie.
- **Návrat:** revert PR.

## TT: prístup zaškrtnutím pre každý level

- **Prečo:** vlastník 22. 12. 2026: prístup na TT patrí do Zobrazenie → Prístupy a limity, zaškrtnuté = level má prístup.
- **Zmena:** nový prepínač „Stolný tenis“ (`dashboard.tt_hub.access`) pre každý level. Bez prístupu sú zamknuté tipy, výsledky, ikona aj upozornenia; pravidlo kontroluje aj server. Nenastavený level je otvorený.
- **Zámok:** level bez prístupu vidí na ikone TT (PC, mobil, menu pod logom) rovnaký zámok ako pri Porovnávači a po kliknutí „Dostupné od úrovne …“. Zamknuté karty TT mali zámok už predtým, pribudol na záložke TT vo Výsledkoch.
- **Nahrádza** výber „Prístup na TT od levelu“ (`min_plan`) v TT kartách. Staršia hodnota platí ďalej a pri prvej zmene sa prevedie na samostatné prepínače. TT karty už len ukazujú stav.
- **Overenie:** offline testy pravidiel a prehliadač 320 až 1440 px. Produkčné nastavenie sa nemenilo.
- **Návrat:** revert PR. Starší server odmietne uložiť konfiguráciu s `access`, preto ju pred návratom odstrániť z konceptu.

## Admin: Model Lab sa znova otvorí

- **Problém:** na produkcii 22. 12. 2026 hodil Model Lab `ReferenceError: fmtStamp is not defined`, len čo prišiel čas publikovanej ponuky. Karta sa nevykreslila a na obrazovke ostala predošlá.
- **Príčina:** pomocník na dátum bol lokálny v časti Kalibrácia, používa ho však aj Model Lab.
- **Oprava:** jedna spoločná funkcia. Test Model Labu mal namiesto pomocníka atrapu, preto chybu nevidel; teraz používa skutočnú funkciu z `app.js`.
- **Riziko a návrat:** len zobrazenie v Admine, revert PR.
- **Overenie (lokálne, bez produkcie):** `node tests/test_admin_model_lab_panel.js` na pôvodnom `app.js` padne, s opravou prejde. Prešli aj `test_admin_training_panel.js`, `test_admin_721_ux.cjs`, `test_admin_722_shadow_ux.cjs` a `tests/browser_admin_split.py`. Oprava na produkcii ešte nie je overená, čaká na nasadenie.
