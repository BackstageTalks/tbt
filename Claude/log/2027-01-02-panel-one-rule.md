# Header icons: one rule for all

- **Owner's rule (2 January):** Horný panel decides whether an icon is shown, Zobrazenie decides access. Without access the icon has a padlock and offers the upgrade, with access it opens.
- **Cause:** Comparator, tournament draw, Live and Results without access needed Zamknúť as well; #2854 fixed only TT and handball.
- **Change:** Zobraziť alone shows every icon. Zamknúť only means the member cannot change it. Admin notes and preview follow the same rule.
- **Also unified after the Codex/Dot review:** Results with the older stored value `hidden`, and Live and Notifikácie on an expired account, carry a padlock too.
- **Unchanged, fail closed:** server access, a module switched off for everyone, Results the server has not confirmed yet, members' own hidden icons, project groups without membership.
- **Test evidence:** `tests/browser_panel_matrix.py` checks 6 levels, 10 icons, show, access and position lock for the real member, the level preview and the Admin picture at 390 and 1440 px; `tests/browser_tt_notify.py` with the published Silver set-up at phone and desktop widths.
- **Risk:** presentation only; levels without access now see more padlocked icons. **Rollback:** revert the PR.

- **Names (owner's request):** Admin card Zobrazenie is now Prístupy, Horný panel is Ikony v paneli, the switch Zamknúť is Zamknúť pozíciu. Only labels; keys and saved settings are the same.
