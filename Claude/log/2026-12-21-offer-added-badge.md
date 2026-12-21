# 2026-12-21: DOPLNENÉ badge for picks added after the morning offer

**Change:** offer rows whose earliest market publication is later than the morning offer (Bratislava 07:00 to 05:00) show a small grey "DOPLNENÉ" / "ADDED" / "DOPLNĚNO" badge under the time, desktop and mobile. STARTED and time-check badges keep priority. Locales de/hu/pl added; Polish "ZAČATÉ" fixed from "ZAKOŃCZONE" (finished) to "ROZPOCZĘTE" (started).
**Evidence:** today's LOCKS Taguchi (issued 08:51) and the aces pick (15:26) get the badge; the two morning LOCKS (05:38) do not. **Tests:** `tests/test_offer_added_badge_20261221.py`. No backend, model or data change. **Rollback:** revert.
**Review fix:** mobile grey override with matching specificity; locale key ADDED (the lookup key) for de/hu/pl.
