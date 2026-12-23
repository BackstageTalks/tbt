# Profil: predĺženie členstva a krajšie karty

**Zmena:** Počas platného členstva sa nedá vybrať nižší level, karta ukáže „Až po skončení Gold“. Aktuálny level s dátumom konca má namiesto „Aktuálny“ tlačidlo „Predĺžiť členstvo“ s jeho odkazom z Adminu a pod ním zostávajúci čas. Doživotný prístup alebo level bez odkazu ostáva „Aktuálny“. Po skončení sú dostupné všetky levely. Rovnako platí stránka účtu.

Karta profilu a karty levelov majú spoločný vzhľad, každý level svoju farbu, väčšie písmo a ukazovateľ zostávajúceho času. Zdvojené riadky Úroveň a Telegram sú preč.

**Testy:** `tests/browser_account_membership.py` (320 až 1280 px).

**Riziko:** Levely vedú na externé odkazy, pravidlo preto platí v appke; kto má starý odkaz uložený, otvorí ho aj naďalej.

**Rollback:** revert tohto PR.
