# Pavúk: zachovať posledný overený žreb po polnoci (#2247)
- Zmena: `public_brackets` zobrazí najnovší `last_seen` deň (max. 3 dni), kým nepribudne dnešný zber.
- Test: `tests/test_bracket_feed.py`, bracket testy.
- Riziko: nízke, iba čítanie. Model, CDB a API volania bez zmeny.
- Rollback: revert PR.
