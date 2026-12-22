# Tenis: kľúč na stávkovú a farebné bodky pri kurze

## Čo a prečo
- Vlastník 22. 12. 2026: Pulse potvrdil jeden kľúč na každú stávkovú a jednu spoločnú zálohu.
  `PULSE` Tipsport, `PULSE_BT` Fortuna, `PULSE_K` Niké, `PULSE_M` záloha.
- Každý kľúč má vlastný limit: 500 volaní za mesiac UTC a 15 za bratislavský deň, s rezervou na každé ďalšie ráno.
- Záloha len pri výpadku alebo odmietnutom kľúči, nikdy pri HTTP 429. Najviac 150 mesačne, lebo ju používa aj stolný tenis (300).
- DOXXbet nemá vlastný kľúč, preto sa už nečíta. Staršie ceny z neho ostávajú platné.
- Doterajší spoločný súčet sa pri prvom behu započíta každému kľúču.
- Namiesto značky SK sú pri kurze bodky stávkových, ktoré presne ten istý tip ponúkajú (trh, hráč, hranica, strana),
  bez ohľadu na zdroj kurzu. Pole `sk_books` obsahuje len n/t/f a mení iba zobrazenie, nie výber, cenu ani výsledky.
- Bodky sú za kurzom v tenise aj v stolnom tenise. Na mobile sú pod sebou, aby sa zmestili. Názvy stávkových na webe nie sú.

## Overenie
Offline testy kľúčov, limitov, zálohy a bodiek, prehliadač 320 až 1440 px a skúška na uloženej ponuke z 22. 12. bez volania API.

## Návrat
Revert PR. Pred ďalším zberom preniesť `usage` v `pulse-sk-state` do pôvodných polí `months` a `daily_calls`.
