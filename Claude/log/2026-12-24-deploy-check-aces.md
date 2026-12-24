# Kontrola nasadenia po zmene kurzov es

**Príčina:** #2656 odstránil z webu vlastný výpočet kurzu es, kontrola po rýchlom nasadení ho však stále hľadala. Nasadenie 24. 12. prebehlo, ale skončilo označené ako chybné a ďalšie kroky sa preskočili.

**Zmena:** kontrola hľadá nové pravidlo `aceWithoutMarketOdds`. Web ani server sa nemenia.

**Overenie:** všetky kontrolné výrazy sú v aplikácii stiahnutej z webu. **Návrat:** revert.
