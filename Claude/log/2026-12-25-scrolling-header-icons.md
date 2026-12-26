# One scrolling icon strip in the header, arranged by the member

- Change: the header has one strip with every icon between the fixed logo and profile. It scrolls sideways only when the icons do not fit, and its edge fades while more icons are hidden. The rules that hid table tennis and handball on narrow phones are gone.
- Settings: **Profil a nastavenia → Ikony v hornom paneli** shows, hides and orders each icon and restores the defaults. The choice is stored with the account (`PUT /api/v1/auth/profile`, conditional write with a revision) and cached on the device for work without a connection.
- Kept: Admin's level defaults and locks, the mandatory Upgrade icon for Bronze and expired accounts, padlocks, badges, the bottom bar and the logo menu. Desktop keeps its icon order and position.
- Default order on phones: Tennis, then Admin's order of the quick icons, then groups, Results, draw and Compare.
- Side effect: the group rocket on desktop now follows its own hidden state and no longer shows to accounts without a group.
- Tests: header, table tennis notices, handball and dashboard browser checks from 320 to 1440 px; storage, endpoint and sync contracts.
- Risk: presentation only. No model, data, access or provider change.
- Rollback: revert this commit; the stored preference is then ignored.
