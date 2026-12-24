# SETY a GEMY: meranie aj pri obnove o 12:15 (#2205)

Slovenské kurzy sa zbierajú o 04:50 a 12:00, súkromné meranie však končilo o 10:59.
Trhy vypísané medzi zbermi sa preto nezmerali. Okno teraz trvá do 13:59.

Každý trh sa pri zápase uloží iba raz, prvé uloženie platí, a vždy pred začiatkom.
Poplach z #2653 berie nový beh do úvahy bez úpravy.

Bez zmeny modelu, výberu, ponuky, cronov a volaní API. Pribudne najviac jedna
úloha merania denne. Prínos nie je zmeraný, produkčný beh ostáva neoverený.
Návrat: revert.
