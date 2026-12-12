# Odstránenie starých členských avatarov (#2278)

- Zmena: zmazané `web/assets/{rookie,pro,elite,legend}_{m,w}.webp`, `goat.webp`, nepoužívaný `blinq-app-icon.svg` a zastaraný `web/VISUAL_ASSETS.md`.
- Dôvod: od #2279 web používa len `bronze/silver/gold/platinum/diamond.webp`; produkcia overená watchdogom (#2280 uzavretý).
- Test: `git grep` – žiadne odkazy na zmazané súbory; CI `checks`.
- Riziko: nízke, len statické súbory bez odkazov.
- Rollback: revert tohto PR.
