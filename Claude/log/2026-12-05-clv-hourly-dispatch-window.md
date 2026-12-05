# Bounded hourly CLV dispatch

Use a serialized hourly path and UTC :00–:19. Skip a provider if any existing run appears in the UTC slot; treat an invalid Actions lookup as a stop. No automatic retry of an accepted dispatch. Existing collector caps, cutoff checks, independent manual/publication triggers and provider access are unchanged.

Offline verification: 106 tests in the dispatch, CLV and pre-start groups; shell syntax passed. Scope: the guard coordinates the hourly job, not independently concurrent manual/publication triggers; a very delayed Actions index is also a limitation, so verify a natural delayed tick. Rollback: revert this scheduling PR only; no data restoration or dispatch.
