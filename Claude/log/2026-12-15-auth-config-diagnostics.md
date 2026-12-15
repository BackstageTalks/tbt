# 2026-12-15 – Diagnostika Firebase init (len serverový log)

- Zmena: `api/tbt/services/auth.py` zapíše pri zlyhaní inicializácie do serverového logu len kategóriu `BLINQ_AUTH_INIT_FAILURE stage=sdk_import|certificate_parse|sdk_initialize` (bez textu výnimky a bez údajov z kľúča). Verejná odpoveď `/api/v1/auth/config` sa nemení.
- Prečo: 2026-12-15 prihlásenie nefunguje (`firebase_server_config_invalid`), nový kľúč nepomohol.
- Test: `tests/test_auth_init_diagnostics.py` (syntetická konfigurácia; log má kategóriu bez kľúča; verejná odpoveď bez diagnostiky) – 2 passed.
- Riziko: nízke. Rollback: revert.
