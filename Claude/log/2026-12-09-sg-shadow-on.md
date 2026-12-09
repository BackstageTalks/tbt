# 2026-12-09 SETY/GEMY shadow zapnutý

- `BLINQ_POINT_SG_SHADOW` predvolene true (data.yml, 2 miesta). Bol false → shadow nezbieral nič.
- Len shadow, nič sa nepublikuje. Návrat: Variable BLINQ_POINT_SG_SHADOW=false.
- Riziko: dlhší point shadow job; API volania bez zmeny (kurzy z pipeline cache).
- Testy: data.yml YAML parse OK; `PYTHONPATH=api:scripts pytest tests/test_sg_selection.py tests/*point_sg* tests/*point_shadow*` → 22 passed. Neoverené: reálny produkčný beh (overí sa ranným behom).
