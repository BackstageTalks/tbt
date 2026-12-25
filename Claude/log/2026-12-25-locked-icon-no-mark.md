# A locked header icon carries no mark for the member

- Change: an icon that Admin locks looks normal in the header and is left out of **Profil a nastavenia → Ikony v hornom paneli**. The card no longer shows padlocks, disabled rows or the fixed logo and profile rows.
- Why: owner's request of 25 December, the way Upgrade behaved for Bronze before.
- Kept: the lock itself, the access padlocks in the logo menu and the member's stored choice. If every icon is locked, the card is hidden.
- Risk: presentation only. Rollback: revert this commit.
