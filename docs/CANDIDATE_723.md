# Kandidát BlinQ 7.2.3 (profil `boost-7.2.3`)

Rovnaké vstupy a kontroly ako 7.2.1. Mení sa len spôsob učenia:

| | 7.2.1 | 7.2.3 |
|---|---|---|
| Zápasy na učenie | od 1. 1. 2024 | od 1. 1. 2022 |
| Kalibrácia | 15/85 obdobia pred testom (asi pol roka) | posledných 60 dní pred testom |
| Stromy | 260 × 15 listov, krok 0,04 | 500 × 31 listov, krok 0,05 |

## Dôkaz

Zjednodušené overenie na tabuľke do 10. 10. 2026: len stromy a Platt kalibrácia, bez výberu zmesi. Nastavenie sa vyberalo na marci až máji 2026, potvrdilo na júni až októbri 2026. Interval je 95 % bootstrap po dňoch.

| Obdobie | Zápasy | Úspešnosť pred → po | Zmena log loss |
|---|---|---|---|
| Výber: marec až máj | 32 226 | 71,62 % → 72,54 % | −0,0115 [−0,0129; −0,0101] |
| Potvrdenie: jún až 10. október | 47 420 | 69,38 % → 70,17 % | −0,0090 [−0,0102; −0,0078] |

- Potvrdenie zopakované skutočným kódom modelu (výber zmesi aj kalibrácie): 69,42 % → 70,18 %, log loss 0,5777 → 0,5686, zmena −0,0091 [−0,0103; −0,0079].
- Exportovaný model pre Porovnávač má 4 MB namiesto 1 MB.
- Log loss sa v potvrdení zlepšil na každej súťaži s aspoň 1 000 zápasmi, najviac na ITF.
- Kratšia kalibrácia sama nepomohla. Dáta od 2022 pomohli až s väčším modelom.
- Umelé skrývanie rebríčka pri učení nepomohlo, preto sa nepoužíva.
- Úspešnosť víťaza nie je dôkaz zisku zo stávok. Kurzy sa tu nehodnotili.

## Pravidlá

- Test ostáva rovnaký ako pri 7.2.1: iba dni, ktoré produkčný model nevidel.
- Profil sa nikdy sám nepovýši do produkcie. Nasadenie schvaľuje vlastník.
- Medzivýpočty vstupov sa zahodia, len keď sa zmení kód, z ktorého sa počítajú, nie pri každej zmene aplikácie.
- Medzivýpočty vstupov zdieľa so 7.2.1, lebo vstupy sú rovnaké.
