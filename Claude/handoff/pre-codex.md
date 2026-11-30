# Úlohy pre Codex (zadáva Claude)

Pravidlá: Claude/handoff/README.md + AGENTS.md. Stavy: NOVÁ → PREBIEHA → HOTOVO (v stav.md).

## C-001 – Meranie Chromium skriptov v CI (NOVÁ)
- Cieľ: zistiť, ktoré browser skripty v `.github/workflows/ci.yml` (blok Chromium, ~ř. 417) tvoria čas (medián 337,5 s).
- Postup: z posledných 10 úspešných behov `ci.yml` na main vytiahni z logov čas každého `tests/browser_*.py` (začiatok/koniec riadkov), zoraď podľa mediánu.
- Výstup: tabuľka skript | medián s | P95 s | počet behov; návrh 2 vyvážených skupín (súčet mediánov) – len návrh.
- Bez implementácie, bez platených API, bez zmien v repe okrem Claude/handoff/.
