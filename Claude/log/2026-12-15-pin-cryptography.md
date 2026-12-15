# 2026-12-15 – Oprava prihlásenia: pin cryptography 46.0.7

- Príčina (VERIFIED cez `auth-init-stage.yml`, run 2026-12-15 12:01 UTC): v Azure (Python 3.11.18, glibc 2.31) zlyhá import `cryptography.hazmat.bindings._rust` (cryptography 50.0.2, wheel manylinux_2_28) → padá `firebase_admin`, `google.cloud.firestore/storage` → `auth_unavailable` (prihlásenie aj feed 503).
- Zmena: `api/requirements.txt` pin `cryptography==46.0.7` (wheel manylinux_2_17, kompatibilný s glibc 2.31).
- Overenie po deployi: `auth-init-stage.yml` → `ready: true`, `/api/v1/auth/config` → 200.
- Riziko: nízke (staršia, stabilná verzia). Rollback: odstrániť pin.
