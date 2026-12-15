# 2026-12-15 – Admin Systém: kontrola prihlásenia (Firebase SDK)

- Zmena: admin diagnostika vracia `auth_runtime` {ready, stage} (allowlist: ready / sdk_import / certificate_parse / sdk_initialize / not_configured); karta „PRIHLÁSENIE · FIREBASE SDK“ v Admin → Systém s vysvetlením. Externý watchdog (`blinq-ui-production-watchdog.yml`, 30 min) nový krok: `/api/v1/auth/config` musí byť 200 a interný stage `ready`, inak run zlyhá (GitHub notifikácia) – funguje aj keď sa do adminu nedá prihlásiť.
- Prečo: 14.–15.12. výpadok prihlásenia (cryptography wheel vs glibc 2.31) bol odhalený až používateľom.
- Test: lokálne `_auth_runtime_health()`; YAML parse; app.js syntax.
- Riziko: nízke. Rollback: revert.
- Review fix: `tests/test_admin_diagnostics_view.js` – fixture s `auth_runtime`, počty 14/12, nový test stavu sdk_import → PASS.
