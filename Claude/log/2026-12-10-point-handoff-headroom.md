# 2026-12-10 Point shadow: pamäťová brána podľa voľnej pamäte

- Ranný beh 48463790155: `point_handoff` preskočený (morning_memory_budget, peak 14 287 MiB > 10 GiB) → SETY/GEMY ani bodový shadow nedostali vstup; deje sa denne.
- `point_handoff` pridaný do `_HEADROOM_PHASES` (1536 MiB skutočne voľnej pamäte), ako selection_diagnostics/paired_capture (voľné bolo ~2,5 GiB).
- Testy: test_comparator_off_critical_path + test_point_shadow_daily → 63 passed.
- Riziko: handoff len streamuje históriu do blobu; pri < 1,5 GiB voľnej pamäte sa stále preskočí. Návrat: revert.
