# 2026-12-09 SETY/GEMY: nezávislý shadow výber

- Pozastavený trh posiela do point shadow celý ocenený pool kandidátov, nie len karty nad legacy prahom.
- Point model vyberá sám s vlastným prahom 0.60 (`shadow_confidence_floor`).
- Publikácia, KPI, champion bez zmeny. Návrat: revert tohto PR.
- Testy: `PYTHONPATH=api:scripts pytest tests/test_sg_selection.py` → 9 passed (nová aserácia `shadow_confidence_floor == {"sets": 0.60}`).
- Riziko: väčší shadow pool pri pozastavenom trhu → viac shadow kariet a dlhší point shadow beh; API volania ostávajú ohraničené existujúcim `projection_odds_cap` (max_events), kurzy prednostne z prefetched cache. Nepozastavené trhy a publikácia nedotknuté.
