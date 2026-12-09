# 2026-12-09 SETY/GEMY shadow zapnutý

- `BLINQ_POINT_SG_SHADOW` predvolene true (data.yml, 2 miesta). Bol false → shadow nezbieral nič.
- Len shadow, nič sa nepublikuje. Návrat: Variable BLINQ_POINT_SG_SHADOW=false.
- Riziko: dlhší point shadow job; API volania bez zmeny (kurzy z pipeline cache).
