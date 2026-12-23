# Kandidát BlinQ 7.2.3 (profil `boost-7.2.3`)

Rovnaké vstupy a kontroly ako 7.2.1; rebríčky pokračujú týždennými zoznamami aj po konci archívu. Mení sa spôsob učenia:

| | 7.2.1 | 7.2.3 |
|---|---|---|
| Zápasy na učenie | od 1. 1. 2024 | od 1. 1. 2022 |
| Kalibrácia | 15/85 obdobia pred testom (asi pol roka) | posledných 60 dní pred testom |
| Stromy | 260 × 15 listov, krok 0,04 | 1 000 × 31 listov, krok 0,04, v každom delení náhodných 30 % vstupov |

## Dôkaz

Zjednodušené overenie na tabuľke do 10. 10. 2026: len stromy a Platt kalibrácia, bez výberu zmesi. Nastavenie sa vyberalo na marci až máji 2026, potvrdilo na júni až októbri 2026. Interval je 95 % bootstrap po dňoch.

| Obdobie | Zápasy | Úspešnosť pred → po | Zmena log loss |
|---|---|---|---|
| Výber: marec až máj | 32 226 | 71,62 % → 72,61 % | −0,0129 [−0,0144; −0,0115] |
| Potvrdenie: jún až 10. október | 47 420 | 69,38 % → 70,21 % | −0,0114 [−0,0127; −0,0101] |

- Potvrdenie zopakované skutočným kódom modelu (výber zmesi aj kalibrácie): 69,42 % → 70,35 %, log loss 0,5777 → 0,5660, zmena −0,0117 [−0,0130; −0,0104].
- Prvá verzia profilu (500 stromov, krok 0,05, všetky vstupy) mala v potvrdení log loss 0,5689. Táto má 0,5665, rozdiel −0,0025 [−0,0031; −0,0018], najviac na ITF mužov. Úspešnosť víťaza sa medzi nimi preukázateľne nelíši.
- Výmenu sme urobili pred prvým pohľadom na konečný test.
- Dáta od 2018 ani menšia váha starých zápasov už citeľne nepridali.
- Exportovaný model pre Porovnávač má 8 MB namiesto 1 MB.
- Kratšia kalibrácia sama nepomohla. Dáta od 2022 pomohli až s väčším modelom.
- Umelé skrývanie rebríčka pri učení nepomohlo, preto sa nepoužíva.
- Úspešnosť víťaza nie je dôkaz zisku zo stávok. Kurzy sa tu nehodnotili.

## Konečný test

Beh 51211851463, kandidát `v7.2.3-v201-20261223T014825921034Z`, vydanie `blinq-candidate-frozen-51211851463-1`. Test: 13 810 zápasov od 27. 10. do 22. 12. 2026, ktoré žiadny z troch modelov pri učení ani kalibrácii nevidel. Všetky tri modely dostali rovnaké vstupy. Interval je 95 % bootstrap po dňoch.

| Model | Úspešnosť | Log loss |
|---|---|---|
| Produkcia 7.2.1 | 70,63 % | 0,5647 |
| Tieňový kandidát z 25. 11. | 71,82 % | 0,5525 |
| 7.2.3 | 72,30 % | 0,5450 |

- Proti produkcii: úspešnosť +1,67 bodu [+1,21; +2,11], log loss −0,0198 [−0,0229; −0,0168].
- Proti tieňovému kandidátovi: úspešnosť +0,47 bodu [+0,09; +0,84], log loss −0,0075 [−0,0090; −0,0060].
- Od 25. 11. (4 187 zápasov) má 7.2.3 proti tieňovému kandidátovi lepší log loss (−0,0081 [−0,0098; −0,0063]), ale úspešnosť víťaza sa preukázateľne nelíši (−0,26 bodu [−0,84; +0,41]).
- Zlepšenie nesú hlavne ITF a Challenger. Hlavný okruh ATP (181 zápasov) a WTA (184) je na záver primalý.
- Istota modelu je mierne opatrná: napríklad pri priemere 74,9 % vyhral vybraný hráč v 76,1 %.
- Porovnávač: export 8,1 MB (1,1 MB po kompresii), 3,8 ms na zápas namiesto 1,0 ms, výsledok zhodný s modelom.
- Po tréningu sme sprísnili párovanie mien v týždenných rebríčkoch (menovec nedostane cudzie miesto). Na rovnakom teste s novými vstupmi: produkcia 70,63 %, tieňový kandidát 71,81 %, 7.2.3 72,24 % (log loss 0,5453). Náskok ostáva; model sa nepretrénoval.
- Automatický prah pre tieň žiada aspoň +2 body úspešnosti, preto by kandidáta sám nezapol. O tieni rozhoduje vlastník.
- Tento test je už použitý. Ďalšie ladenie musí mať novšie dáta.

## Pravidlá

- Test ostáva rovnaký ako pri 7.2.1: iba dni, ktoré produkčný model nevidel.
- Profil sa nikdy sám nepovýši do produkcie. Nasadenie schvaľuje vlastník.
- Medzivýpočty vstupov sa zahodia, len keď sa zmení kód, z ktorého sa počítajú, nie pri každej zmene aplikácie.
- Medzivýpočty vstupov zdieľa so 7.2.1, lebo vstupy sú rovnaké.
