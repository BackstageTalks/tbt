# 2026-12-24: dvojchyby pod všeobecným označením a slovenské kurzy na štvorhru

## Čo a prečo
- **Dvojchyby:** Pulse ich pri bet365 a Betfairi posiela ako `OTHER`. Slovenský čítač poznal iba presné označenie, takže by také
  hranice zahodil. Teraz rozhoduje aj názov trhu. Tip môže vzniknúť, len keď názov určí práve jedného hráča. Set, gem, esá,
  handicap a nejasné názvy sa nikdy neocenia.
- **Štvorhra:** čítač zahadzoval každý zápas dvojíc. Teraz si z tej istej odpovede uloží kurz na víťaza a doplní ho len tam, kde ho
  nemá API PRO ani druhý zdroj. Musia sedieť všetci štyria hráči a začiatok do 30 minút. Pravidlá výberu štvorhry sa nemenia.
- **Sety a gemy:** bez zmeny. V odpovedi z 19. 12. majú všetky tri kancelárie hlavné hranice správne označené.
- **Tiché meranie:** `scripts/df_foreign_report.py` porovná uložené modelové dvojchyby s uloženými cenami bet365 a Betfairu.
  Spúšťa sa ručne, iba číta a vypíše počty. Zahraničná cena sa k žiadnemu tipu nepridá.

## Riziko
Môžu pribudnúť verejné tipy na štvorhru a dvojchyby so slovenským kurzom. Žiadne volania navyše, žiadna zmena modelu ani CDB.
Prepínač dvojchýb pre hlavný pavúk ATP/WTA ostáva vypnutý.

## Overenie
Testy čítača, štvorhry a merania. Skutočná slovenská hranica na dvojchyby zatiaľ overená nie je, žiadna nebola v ponuke.

## Návrat
Revert PR. Uložené riadky štvorhry po ôsmich hodinách prestanú platiť samy.
