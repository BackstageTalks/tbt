# Results: morning offer and added picks (table tennis, handball)

Owner request of 28 December. New filter "Ponuka" in the results of both sports: Všetky (default), Bez doplnených, Iba doplnené. Record, hit rate, odds, ROI, units and sample follow it. Added rows show DOPLNENÉ under the time.

- TOP in table tennis and both handball cards use the `added` mark stored at issue.
- Table tennis LOCKS store no mark. The results view derives it from the stored issue time with the rule of TOP: the first issue of the day, from 06:00 to 09:00 Bratislava, is the base offer.
- The filter runs before a TOP and LOCKS duplicate is merged, so a match in the morning LOCKS stays in "Bez doplnených" when TOP took it later.
- `browser_sport_categories.py` now runs in CI.

Checked offline in Chromium at 360 to 1600 px and with the unit tests. `browser_tt_page.py` fails in its last step also on main (an old text for 08:00), not changed here. Tennis gets the same filter later with the two price waves. No change of model, data or offer. Revert this change to remove the filter.
