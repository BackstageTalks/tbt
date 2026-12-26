# Header panel: every choice belongs to Admin, locked rows are grey

- Owner's request: nothing in Admin → Horný panel may be fixed in code. Show, lock and order now work for every icon and level, including Upgrade on Bronze and expired accounts; the server accepts those rules.
- Admin's setting is the level default. A level Admin has never set still starts Bronze and expired accounts with a shown, locked Upgrade. The published rules already lock Upgrade there, so nothing changes until Admin publishes.
- A member sees an icon locked by Admin as a grey row in the profile (checkbox and arrows disabled) instead of a missing row. The header itself is unchanged.
- Access rules, stored member choices and synchronization are unchanged.

## Tests

- Full pytest: 8,914 passed. `browser_tt_notify` (320, 390, 1440), `browser_admin_split`, `browser_preproduction_r61` and `navigation_sync_contract` pass locally.
- `browser_mobile_header` fails in the local container at the KPI text fit at 320 px, as it does on unchanged main; it passes in CI. CI was green on 054fc867.

## Risk

- Admin can now hide Upgrade from Bronze and expired accounts, which removes their shortest way to a higher level. This is the owner's choice and is reversible in Admin.
- No stored member choice, access rule or data is changed.

## Rollback

- First publish Upgrade as shown (Zobraziť on) for Bronze and expired in Admin → Horný panel: the previous validator rejects a configuration that hides it there. Then revert this commit and deploy the web and API as usual.
