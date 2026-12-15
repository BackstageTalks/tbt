# 2026-12-15 – Interný endpoint fázy Firebase init

- Zmena: `GET /api/v1/internal/auth-init-stage` (len s `X-Blinq-Worker-Token`) vráti `ready` alebo `stage` z allowlistu (sdk_import / certificate_parse / sdk_initialize / not_configured); workflow `auth-init-stage.yml` (ručne) ho prečíta. Žiadne údaje z kľúča ani text výnimky; verejný `auth/config` bez zmeny.
- Prečo: Application Insights pre SWA nie je dostupné (komponent neexistuje), serverový log z #2360 sa nedá prečítať; prihlásenie nefunguje od 14.12. večer.
- Test: `tests/test_auth_init_stage_endpoint.py` (401 bez tokenu, kategória so syntetickou konfiguráciou).
- Riziko: nízke. Rollback: revert.
