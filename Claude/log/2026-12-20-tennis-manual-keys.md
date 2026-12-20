# Manual TennisRaptor and API.SH collection

Choose a single configured provider and slot. Default check verifies configuration
without a provider call. API.SH K and L have no active collector. No CDB writes.
One manual claim per account per Bratislava day. When manual goes first, nightly
skips that account. Otherwise only the remaining allocation is available.
Shared storage, concurrency, refusal cooldowns, rolling spend and request history
apply. Interrupted reservations stay charged. Manual reports live under manual,
separate from the nightly yield dashboard.

Offline tests cover CLI selection, collection, reservations and failure handling.
Revert the workflow and collector together, retaining manual spend accounting
through the rolling window to avoid double spending.
