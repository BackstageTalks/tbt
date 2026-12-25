# What a lock in Admin → Horný panel shows to the member

- With access: a locked icon looks normal and is left out of **Profil a nastavenia → Ikony v hornom paneli**. No padlock, no disabled row, as Upgrade behaved for Bronze before.
- Without access: the icon stays hidden, unless Admin turns on both Zobraziť and Zamknúť. Then it shows with its padlock and a click offers the upgrade.
- Results gets a real padlock like the other icons. Expired and trial accounts get the upgrade offer for table tennis and handball instead of an empty page.
- The editor says which of these applies and shows the padlock in its preview.
- If every icon is locked, the member's card is hidden. The stored choice stays.
- Why: owner's requests of 25 December. A padlocked icon grants no access; the server rules are unchanged.
- Risk: presentation only. Rollback: revert this commit.
