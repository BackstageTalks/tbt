# Admin: jedna lišta, účty po 20, zbalené bannery a API

Rozhodnutie vlastníka z 22. 12. 2026 po prehliadke celého Admina. Obsahuje aj PR #2569 (prístup na TT) a #2571 (Model Lab).

- **Lišta:** do 900 px mal Admin dve sady ikon (TT dvakrát) a rámik okolo pravej. Teraz má jeden rad ikon ako ostatné stránky.
- **Po nasadení:** stránka otvorená pred nasadením načítala nový panel k starému `app.js` a karty padali. Pri nesúlade verzie sa raz sama obnoví, pri opakovaní ponúkne tlačidlo.
- **API:** skryté tri nepoužívané API (AllSportsAPI2, Tennis Live, Tennis Predictions). Hlavný PropLine nemal meranie od 15. 12., lebo jeho klient hlavičky nehlásil; teraz ich hlási bez volania navyše. Nastavenie obnovy je zbalené.
- **Účty:** 20 na stranu, filter a hľadanie idú cez všetky a vrátia prvú stranu.
- **Bannery:** nastavenia Desktop a Mobil sú zbalené a po úprave ostanú otvorené.
- **Ponuka:** „TOP: núdzové doplnenie“ funguje (testy výberu aj prenosu prepínača), preto ostáva. Opravený je iba popis: minimum kurzu je 1,50, nie 1,40.
- **Bez zmeny na želanie vlastníka:** výpočet „Všetky“ v Mesačnom výkone, hranica LIVE workera, rebríček v Ponuke a texty Dashboardu.
- **Overenie (lokálne):** nový `tests/browser_admin_cleanup.py` (390 až 1440 px, jedna obnova bez slučky), všetky `browser_admin_*` a testy kvót prešli. Produkcia neoverená, čaká na nasadenie.
- **Návrat:** revert PR.
