# Model: aktuálny rebríček aj po konci archívu (22. 12. 2026)

- **Chyba:** archív ATP končí 8. 6. 2026, WTA 21. 9. 2026. Vstup platí 14 dní, potom model dostával pri každom zápase „rebríček neznámy“, bez upozornenia.
- **Oprava:** zoznam ATP/WTA, ktorý sa už sťahuje pre karty hráčov, sa raz za týždeň uloží s dátumom. Použije sa iba na zápasy po tomto dni; archív sa neprepisuje. Žiadne nové API volania.
- **Obmedzenie:** zoznam má asi 500 hráčov na okruh, preto pomôže hlavne ATP, WTA, Challenger a WTA 125, nie väčšine ITF. Vplyv 4- a 12-týždňového trendu sa vráti až po uložení ďalších týždňov.
- **Kontrola:** `rank_feature_inputs.current_ranking_lists` v logu behu ukazuje posledný dátum a vek. Model sa nemení. Návrat: revert PR.
