# 2026-12-15 – Prihlásenie: ktorý import padá

- Zistenie: `auth-init-stage` vrátil `stage=sdk_import` (Firebase Admin SDK sa v Azure nenačíta). Balíky z Oryx buildu sú identické s posledným funkčným deployom (bbbf6e6) → zmena v runtime prostredí.
- Zmena: pri `sdk_import` endpoint (len worker token) vráti verziu Pythonu/libc/abi a zoznam modulov, ktoré sa nenačítajú (meno modulu + trieda výnimky). Žiadne tajomstvá.
- Test: existujúci test endpointu. Riziko nízke. Rollback: revert.
