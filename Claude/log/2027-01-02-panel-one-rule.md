# Header icons: one rule for all

- **Owner's rule (2 January):** Horný panel decides whether an icon is shown, Zobrazenie decides access. Without access the icon has a padlock and offers the upgrade, with access it opens.
- **Cause:** Comparator, tournament draw, Live and Results without access needed Zamknúť as well; #2854 fixed only TT and handball.
- **Change:** Zobraziť alone shows every icon. Zamknúť only means the member cannot change it. Admin notes and preview follow the same rule.
- **Unchanged:** server access, INFO & LIVE switched off for a level, handball switched off, members' own hidden icons.
- **Test evidence:** `tests/browser_tt_notify.py` with the published Silver set-up at phone and desktop widths.
- **Risk:** presentation only; levels without access now see more padlocked icons. **Rollback:** revert the PR.

- **Names (owner's request):** Admin card Zobrazenie is now Prístupy, Horný panel is Ikony v paneli, the switch Zamknúť is Zamknúť pozíciu. Only labels; keys and saved settings are the same.
