# TT: prístup zaškrtnutím pre každý level

- **Prečo:** vlastník 22. 12. 2026: prístup na TT patrí do Zobrazenie → Prístupy a limity, zaškrtnuté = level má prístup.
- **Zmena:** nový prepínač „Stolný tenis“ (`dashboard.tt_hub.access`) pre každý level. Bez prístupu sú zamknuté tipy, výsledky, ikona aj upozornenia; pravidlo kontroluje aj server. Nenastavený level je otvorený.
- **Zámok:** level bez prístupu vidí na ikone TT (PC, mobil, menu pod logom) rovnaký zámok ako pri Porovnávači a po kliknutí „Dostupné od úrovne …“. Zamknuté karty TT mali zámok už predtým, pribudol na záložke TT vo Výsledkoch.
- **Nahrádza** výber „Prístup na TT od levelu“ (`min_plan`) v TT kartách. Staršia hodnota platí ďalej a pri prvej zmene sa prevedie na samostatné prepínače. TT karty už len ukazujú stav.
- **Overenie:** offline testy pravidiel a prehliadač 320 až 1440 px. Produkčné nastavenie sa nemenilo.
- **Návrat:** revert PR. Starší server odmietne uložiť konfiguráciu s `access`, preto ju pred návratom odstrániť z konceptu.
