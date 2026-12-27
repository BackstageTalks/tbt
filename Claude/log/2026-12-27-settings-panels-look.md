# Notifications and Icons in the BlinQ look

- Change: in the profile window, Notifications and Icons use the green card of the Profile tab instead of the old blue one; every icon row has a fixed order (icon, name, order buttons, switch) and the same switch as Notifications. CSS only.
- Evidence: rendered fixture with the real stylesheets at 1000, 390 and 360 px: one card background instead of two, no horizontal overflow, equal row heights, a click on the name still toggles the switch. Not checked in a signed-in account.
- Test change: `browser_tt_notify.py` measured the whole label, switch included; it now measures the name itself and also requires the switch to sit behind the arrows inside the row.
- Risk: low, rules are limited to `.ap-pane`; no logic, data, API or model change.
- Rollback: revert this commit.
