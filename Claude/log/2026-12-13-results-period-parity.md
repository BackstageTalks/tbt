# Výsledky — obdobia podľa limitu v Admine + jednotné časové okno (#2315, časť 1)

**Zmena:** Výber obdobia vo Výsledkoch ukazuje Dnes a všetky obdobia ≤ `results_history_hours` z Adminu (napr. 14 dní → Dnes, 24h, 48h, 3d, 7d, 10d, 14d). Nepovolené obdobia sa nezobrazujú. Pri neobmedzenom prístupe ostáva plný zoznam. Serverový orez histórie (`_filter_result_history`) už nepoužíva klzavých `now - hours`, ale N celých betting days 06:00–06:00 Europe/Bratislava (aj pri DST), teda rovnaké okno ako UI pri zapnutom Betting day.

**Testy:** `tests/test_results_period_window.py` (14d, 05:59/06:00, DST, filter). Entitlement a membership-category testy prechádzajú. `test_failed_allocation_write…` padá už na `main` (chýba azure v lokálnom prostredí).

**Riziko:** Server môže vrátiť niekoľko hodín histórie navyše na začiatku najstaršieho dňa, a to presne v rámci okna, ktoré UI zobrazuje. Nemenia sa práva, predikcie, CDB ani KPI metodika.

**Rollback:** revert tohto PR.

**Zostáva (#2315):** audit parity KPI Admin-simulácia vs člen na produkčnom snapshote.
