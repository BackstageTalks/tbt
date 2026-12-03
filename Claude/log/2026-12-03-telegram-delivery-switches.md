# Independent Telegram delivery switches (#2046)

Admin can independently stop routine Telegram offer and result deliveries. Verified existing config without the new keys keeps today's routing and effective behavior. The daily offer, existing scheduled/manual offer, separate aces, and automatic results consult the matching gate. Legacy schedule settings, destinations, and historical reissue workflows remain separate.

A reserved attempt stopped at the delivery gate keeps only acknowledged message IDs and is terminal. It is not labelled sent and is not replayed after re-enabling. An ambiguous transport error is not a switch stop or a confirmed receipt. In-flight requests cannot be recalled.

Offline verification: cover all switch combinations, legacy defaults, unavailable/malformed config, reservation stops before and between messages, re-enable/no replay, and full receipt parity. Do not send live Telegram messages. No config, secret, production, pick, or KPI changes are part of preparation. Rollback: revert this source change; leave any durable stopped delivery records for operator review, never replay them automatically.

Local evidence: 247 Telegram contract and delivery regressions, plus Admin schema and mocked read-back tests. The browser case has no local Chromium binary and is included in hosted CI. The production Admin state and real delivery were not exercised.
