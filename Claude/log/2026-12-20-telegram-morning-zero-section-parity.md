# Verify empty TOP and VALUE in early Telegram website parity

- The existing optional exact website readback compared only sections returned by `select_groups`, which omits empty categories. That let an entire TOP or VALUE section go missing from Telegram even when exact website contracts for the section were present.
- Compare both symmetric sections against exact same-generation website contracts, including explicit empty lists. Keep ESÁ subset semantics and the existing all-empty rejection. No workflow activation, account entitlement changes, retries, or provider requests.
- Local proof on base `0e74e06e6daceaf211d50dd8695046202d82113a`: four new targeted cases failed before the change; 93 tests passed afterward in the morning readback, publisher, exact receipt fence, daily cron contract, publication barrier, and final offer source suites.
- Risk: if the optional checked path sees a missing TOP or VALUE readback field, it now rejects the delivery instead of treating missing evidence as empty. The current readback producer always emits both keys. No historical cause is claimed and no production offer or Telegram delivery was tested.
- Rollback: revert this commit; leave the daily schedule, historical receipts, and optional check configuration unchanged.
