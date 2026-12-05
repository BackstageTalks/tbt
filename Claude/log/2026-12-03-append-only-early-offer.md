# #1979 Early publication and supplementary offer replay

After issuance, deduplicate additions by canonical match ID (legacy event ID) and market across sections. Carry already-issued cards first and fail closed if an issued commitment disappears. TOP/VALUE/ACE retain their existing Telegram reservation policy. C-033 review 7411371411: recovery start filtering runs only when the early flag is ON. Drop unsafe new cards (including the five-minute reserve) with an aggregate alert, keep exact issued cards; if every card would disappear, retain original bytes with the main-compatible availability alert. Invalid structure or missing issued contracts still fail closed. OFF uses the original main fresh() read/check/write contract. Downstream confirmation and Telegram guards remain unchanged. Check every market category against the real clock, the 06:01 selection boundary and any earlier start on the card or ledger. Confirmation rechecks the card and ledger clocks.

Offline: simulated confirmation at 05:45 across CET, CEST and both DST transitions (4/4). Targeted publication suites passed, except the existing POSIX 0600 assertion on Windows. The 3 December morning run 47026759944 confirmed at 06:14:37 Bratislava; early-mode repository variable absent at inspection. No production activation.

Risk: an incomplete or expired cached candidate requires fresh preparation. Rollback: revert this PR.

C-033 regression fixtures updated for 06:04/06:07, all-new fallback, issued survivor, invalid structure, OFF bytes and CET/CEST/06:01. New HEAD CI pending; the prior tests above are historical evidence only. Risk: the explicitly approved all-new fallback retains unsafe candidates as main did; it is not proof of safe issuance. Review required before merge.
