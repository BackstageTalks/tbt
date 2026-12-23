# Model: aktuálny rebríček aj po konci archívu (22. a 23. 12. 2026)

- **Chyba:** archív ATP končí 8. 6. 2026, WTA 21. 9. 2026. Vstup platí 14 dní, potom model dostával pri každom zápase „rebríček neznámy“, bez upozornenia.
- **Oprava:** archív pokračuje pondelkovými zoznamami, ktoré `rank_weekly.py` ukladá do `tbt-data`. Rovnaký spoločný vstup používa tréning aj predikcia. Zoznam platí iba pre zápasy po svojom dátume, archív sa neprepisuje.
- **Poistky:** oba zdroje sa musia zhodovať na poslednom spoločnom dátume (ATP 99,9 %, WTA 99,6 % hráčov do dvoch miest). Iný zápis mena sa spáruje iba podľa miesta, bodov a časti mena; nejasný hráč zostane bez rebríčka. Archívny hráč, ktorý v spoločnom zozname chýba, nedostane rebríček len podľa rovnakého mena, mohol by to byť menovec. Keď zoznamy chýbajú, platí pôvodný archív.
- **Tréning:** zoznamy sú jeden súbor v zmrazených vstupoch behu, takže sa počas behu nezmenia.
- **Meranie:** ATP zápasy 1. 6. až 10. 10. 2026 s novým rebríčkom (5 314), produkčný model: log loss −0,0013 [−0,0028; 0,0000], úspešnosť bez preukázanej zmeny. Rebríček majú obaja hráči pri 21 až 33 % zápasov ATP mesačne, predtým 0 %. Väčšina ITF zostáva bez neho (zoznam má 900 hráčov).
- **Kontrola:** `weekly_lists` v logu behu ukazuje posledný dátum a stav. Artefakt modelu sa nemení, živé pravdepodobnosti áno. Návrat: revert PR.
