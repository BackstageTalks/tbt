# Rovnaké KPI na hlavnej stránke pre všetky členstvá (#2422)

- **Zmena:** prepínač v Admine „Rovnaké KPI pre všetky členstvá ako v Admine" (`dashboard.shared_home_kpis`), predvolene vypnutý. Po zapnutí a publikovaní dostanú ROOKIE až GOAT tie isté štyri čísla ako domovská stránka Admina vrátane TODAY. Vzorce, AUTO, obdobia, Ponuka, detail, Výsledky ani oprávnenia sa nemenia.
- **Princíp:** všetky zdroje sa čítajú čerstvé pri každej požiadavke ako doteraz. Opakovane sa použije len výsledok výpočtu, ak je obsah vstupov zhodný a žiadny riadok neopustil časové okno. Zapisovatelia nič nezneplatňujú. V pamäti procesu sú iba štyri hodnoty, najviac 8 záznamov.
- **Testy:** zhoda s Adminom pre všetky metriky a obdobia, vzorky 0/1/2, opravy, vylúčenia, statusy, výpadky zdrojov, rollback, hranice okien −1 µs / presne / +1 µs, súbežnosť, anonym 401, pozastavený účet 403, odpoveď mimo KPI bez zmeny. Chromium 390 a 1440 px.
- **Výkon (lokálne, syntetické dáta, handler s dekódovaním archívu), p50/p95 ms vypnuté → zapnuté:** 1 000 riadkov, 8 klientov 177/238 → 176/231; 5 000 riadkov, 8 klientov 937/1150 → 959/1156. Prvý výpočet po zmene vstupov, 1 klient: 44/66, resp. 269/307. Produkcia a mobil nemerané.
- **Riziko:** pri jedinom TOP tipe dňa ukáže priemerný kurz aj nižším úrovniam jeho presný kurz. Pri výpadku zoznamu vylúčení zdieľa členská stránka dnešné správanie Admina.
- **Návrat:** vypnúť prepínač a publikovať, alebo revert PR.
