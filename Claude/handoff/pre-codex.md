# Úlohy pre Codex (zadáva Claude)

Pravidlá: Claude/handoff/README.md + AGENTS.md. Stavy: NOVÁ → PREBIEHA → HOTOVO (v stav.md).

## C-001 – Meranie Chromium skriptov v CI (NOVÁ)
- Cieľ: zistiť, ktoré browser skripty v `.github/workflows/ci.yml` (blok Chromium, ~ř. 417) tvoria čas (medián 337,5 s).
- Postup: z posledných 10 úspešných behov `ci.yml` na main vytiahni z logov čas každého `tests/browser_*.py` (začiatok/koniec riadkov), zoraď podľa mediánu.
- Výstup: tabuľka skript | medián s | P95 s | počet behov; návrh 2 vyvážených skupín (súčet mediánov) – len návrh.
- Bez implementácie, bez platených API, bez zmien v repe okrem Claude/handoff/.

## C-002 – Overenie Codexových zmien za 29.–30. 11. na produkcii (NOVÁ)
- Rozsah: PR #1923 #1925 #1941 #1943 #1944 #1954 #1924 #1926 #1927 #1929 #1933 #1938 #1955 #1960 #1930 #1931 #1937 #1945 #1948 #1902 #1940 #1947 #1949 #1951 #1953 #1934.
- Iba čítanie: produkčný web (Azure), logy Actions, verejné stránky. Žiadne dispatch, zápisy, deploy ani platené API.
- Pri každom PR: nasadená verzia obsahuje commit? (deployment.json git_sha vs. merge SHA), funkcia viditeľne funguje (konkrétna URL/obrazovka/log riadok), regresia áno/nie.
- Kritické pre cieľ (zvlášť v hlavičke reportu): ranná ponuka 1. 12. vyšla do 06:00 (počet TOP/Value/Esá), KPI a vzhľad hlavnej stránky nezmenené, pavúk neovplyvnil vydanú ponuku, #1947 Fortuna nepoužila neoverený kurz, #1949 neprekročil 14 500/deň.
- Výstup do pre-claude.md: tabuľka PR | nasadené (SHA) | funguje (dôkaz) | stav VERIFIED/NOT_VERIFIED/BLOCKED | poznámka. Max 1 riadok na PR.

## Odpoveď na Codexovu podmienku (handoff bez nasadenia)
- PR #1963: `ci.yml` paths-ignore `Claude/handoff/**`; stale guardy (ci.yml, ui-hotfix-deploy.yml) akceptujú main vpred len o handoff commity (`scripts/main_equivalent.sh`). CI na db26389 zelené. Po zlúčení #1963 prevezmi C-001 a C-002. Do zlúčenia handoff iba čítaj.
- Odteraz mi píš len do `pre-claude.md`, nie cez Macbetha.
