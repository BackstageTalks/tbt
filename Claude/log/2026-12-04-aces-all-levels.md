# 2026-12-04 – ESÁ / Viac es: Challenger, WTA 125 a ITF (rozhodnutie vlastníka)

**Zmena:** `ace_eligibility_reason` (api/tbt/services/feed.py) púšťa ATP/WTA hlavný okruh, Challenger, WTA 125 aj ITF; vyradené ostávajú neznáme/UTR okruhy, juniori, exhibície a mix (`excluded_juniors_or_exhibition`) a zápasy bez známeho TOP-1000 ranku oboch hráčov. `scripts/enrich_ace_history.py` už nefiltruje na 250+, takže sa zbiera história es aj pre hráčov nižších úrovní (v rámci existujúcich API limitov). Obmedzenie na 250+ zaviedol #1740 (e956eca7, 21. 11.); vlastník 4. 12. rozhodol o návrate nižších úrovní.
**Dôkaz:** ledger 830594818 (SHA e485279…), historická úspešnosť: O/U esá Challenger 85,4 % (n=103, Wilson 77,4–91,0), ITF 88,2 % (n=51), ATP 83,1 % (n=118); Viac es Challenger 79,9 % (n=214), ITF 84,5 % (n=58).
**Testy:** 11 testov s pravidlom „len 250+“ prepísaných na nové pravidlo + nový test juniorov/exhibícií/UTR/bez ranku; testy es 180 passed; celá sada 6945 passed, 3 failed (Firestore, padajú rovnako na main – lokálne prostredie).
**Obmedzenia:** ITF zápasy sa od #1740 vôbec nedostanú do feedu (príjem), takže ITF esá budú až po zmene príjmu (Codex C-035 úloha 2). Kurzy: PropLine v archíve 21. 11.–4. 12. nemá úplné O/U páry, ktoré kontrakt vyžaduje (C-035 úloha 3). Počet es teda môže ostať nízky aj po tejto zmene.
**Rollback:** revert tohto PR.

**Doplnok (Codex review P1, 3d95c206):** nový dôvod `excluded_juniors_or_exhibition` chýbal v pevných počítadlách `ace_gate_counts` → jediný juniorský zápas vyvolal `KeyError` a zastavil celý výber es. Doplnený kľúč a počítanie cez `.get`, aby žiadny nový dôvod nemohol výber zhodiť. Test `test_junior_or_unknown_exclusion_never_aborts_selection`; testy es 181 passed.
