# 2026-12-04 – Kvóta: jedna chýbajúca hlavička nezastaví celý zber

**Zmena:** `RapidTennisClient` (api/tbt/providers/rapidapi.py) pri chýbajúcej hlavičke `x-ratelimit-requests-remaining` už nezastaví zber hneď. Toleruje najviac 2 chýbajúce hlavičky po sebe, a to len keď každú požiadavku rezervuje spoločný rozpočet (`request_budget`, podľa AGENTS.md záväzný zdroj pravdy) a posledný známy zostatok poskytovateľa nie je pod rezervou. Tretia chýbajúca po sebe, neplatná hlavička alebo zostatok ≤ rezerva stále zastavia (fail-closed). Prítomná hlavička počítadlo vynuluje. Bez spoločného rozpočtu platí pôvodné správanie.
**Dôvod:** T24 4. 12. (run 47403917707) skončil `Provider rate-limit remaining header missing` pri 71/15 000 požiadavkách. Zbytočne stratený zber kurzov.
**Testy:** `test_missing_header_tolerated_only_with_shared_budget_and_bounded`, `test_header_presence_resets_tolerance_and_low_remaining_never_tolerated`; existujúce testy ochrany (vrátane fail-closed bez rozpočtu) bez zmeny; test_shared_api_budget 50 passed.
**Riziko:** najviac 2 požiadavky bez overenia hlavičky, stále rezervované v spoločnom rozpočte. Limity 15 000 / 14 500 / rezerva 500 bez zmeny.
**Rollback:** revert tohto PR.

## Addendum — Codex review P1/P2
- P1: tolerance only applies with an active shared budget ledger (`_shared_reservation`); a local-only budget keeps the strict header guard.
- P2: a tolerated miss debits the last known `rate_limit_remaining` by 1; at or below the reserve it is never tolerated.
- Tests: 4 new in tests/test_shared_api_budget.py; full suite green (apart from local import-path issues in r61).
