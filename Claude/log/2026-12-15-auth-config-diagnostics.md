# 2026-12-15 – Diagnostika Firebase init v /api/v1/auth/config

- Zmena: pri `firebase_server_config_invalid` vráti `init_failure` (fáza import/credential + trieda výnimky) a `key_shape` (dĺžka, úvodzovky, typ nových riadkov, BEGIN/END, tvar e-mailu). Žiadny materiál kľúča.
- Prečo: 2026-12-15 prihlásenie nefunguje; nový kľúč nepomohol, treba vidieť skutočnú príčinu.
- Test: lokálne s neplatným kľúčom → 503 + ValueError/credential, key_shape bez obsahu.
- Riziko: nízke (len metadata). Rollback: revert.
