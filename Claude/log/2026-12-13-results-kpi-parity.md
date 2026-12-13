# Výsledky — jednotná KPI metodika Admin vs člen (#2315, časť 2)

**Zmena:** `localResultMetrics` mal vetvy, ktoré závisia od roly. Pri vybranom členstve v Admine počítal PRIME (Short Odds) do jednotiek a ROI a člen nie. Produkcia, 7 dní: Admin LEGEND mal ROI 22,9 % a +69,82u, Platinum 38,9 % a +71,50u, pri rovnakých 305 tipoch a bilancii 257-48-32. Teraz sa vo všetkých pohľadoch použije schválené backendové pravidlo: PRIME sa počíta do bilancie a priemerného kurzu, nie do jednotiek ani ROI. Rovnako platí výpočet kurzov pre ACES/DF.

**Testy:** `browser_member_results.py` PASS (očakávanie pre PRIME upravené podľa backendového pravidla), `browser_results_betting_day.py`.

**Riziko:** Admin pri vybranom členstve ukáže iné ROI ako doteraz, rovnaké ako člen. Predikcie, ledger ani CDB sa nemenia.

**Rollback:** revert tohto PR.
