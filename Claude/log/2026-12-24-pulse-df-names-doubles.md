# 2026-12-24: dvojchyby pod všeobecným označením

- **Prečo:** Pulse posiela dvojchyby pri bet365 a Betfairi ako `OTHER`. Slovenský čítač poznal iba presné označenie, takže by také
  hranice zahodil.
- **Zmena:** rozhoduje aj názov trhu. Tip môže vzniknúť, len keď názov určí práve jedného hráča. Set, gem, esá, handicap a nejasné
  názvy sa nikdy neocenia.
- **Tiché meranie:** `scripts/df_foreign_report.py` porovná uložené modelové dvojchyby s uloženými cenami bet365 a Betfairu. Spúšťa
  sa ručne, iba číta a vypíše počty. Zahraničná cena sa k žiadnemu tipu nepridá.
- **Štvorhra:** táto časť PR vypadla, rieši ju #2651.
- **Riziko:** môžu pribudnúť verejné tipy na dvojchyby so slovenským kurzom. Žiadne volania navyše, model ani CDB sa nemenia, prepínač
  dvojchýb pre hlavný pavúk ATP/WTA ostáva vypnutý. Skutočná slovenská hranica zatiaľ overená nie je, žiadna nebola v ponuke.
- **Návrat:** revert PR.
