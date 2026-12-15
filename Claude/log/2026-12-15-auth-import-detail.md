# 2026-12-15 – Prihlásenie: detail chyby importu

- Zistenie (auth-init-stage, 12:01 UTC): Python 3.11.18, glibc 2.31; nenačíta sa `cryptography.hazmat.bindings._rust` (+ firestore/storage/firebase_admin). Balíky identické s funkčným 14.12.
- Pin `cryptography==46.0.7` nejde (pywebpush 2.5 vyžaduje ≥47; všetky verzie 47–50 majú wheel manylinux_2_28, ktorý by Oryx vybral rovnako) → zrušený.
- Zmena: endpoint (len worker token) pri `sdk_import` vráti aj text ImportError (len názvy knižníc/ciest, bez tajomstiev), veľkosť `_rust*.so` a veľkosť `api/` – overí hypotézu orezaného balíka (feed.json 34 MB) vs. ABI.
- Riziko nízke. Rollback: revert.
