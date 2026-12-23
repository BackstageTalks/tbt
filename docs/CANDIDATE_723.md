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

## Pravidlá

- Test ostáva rovnaký ako pri 7.2.1: iba dni, ktoré produkčný model nevidel.
- Profil sa nikdy sám nepovýši do produkcie. Nasadenie schvaľuje vlastník.
- Medzivýpočty vstupov sa zahodia, len keď sa zmení kód, z ktorého sa počítajú, nie pri každej zmene aplikácie.
- Medzivýpočty vstupov zdieľa so 7.2.1, lebo vstupy sú rovnaké.
