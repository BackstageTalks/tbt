# 2026-12-15 – Oprava prihlásenia: cryptography wheel manylinux2014

- Príčina (VERIFIED, `auth-init-stage.yml` 14:05 UTC): `_rust.abi3.so` vyžaduje `GLIBC_2.33`, runtime SWA Functions má glibc 2.31. Oryx builder už vyberá wheel `manylinux_2_34` (novší build image) → ImportError → firebase_admin sa nenačíta → `auth_unavailable` (prihlásenie aj feed 503) od 14.12. večer.
- Zmena: `api/requirements.txt` – `cryptography` ako priama URL na wheel `cp311-abi3-manylinux2014_x86_64` tej istej verzie 50.0.2 (s sha256). Lock bez zmeny.
- Test: čistý Python 3.11 venv, `pip install -r api/requirements.txt` → nainštalovaný tag manylinux_2_17, `firebase_admin.auth` import OK.
- Overenie po deployi: `auth-init-stage.yml` → `ready: true`; `/api/v1/auth/config` 200.
- Riziko: nízke. Rollback: odstrániť riadok.
