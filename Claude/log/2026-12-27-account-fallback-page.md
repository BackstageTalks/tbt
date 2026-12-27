# Account page behind a missing payment link: readable and usable

- Finding: P1-03 of the re-audit #2722.
- Change: styles only. Access, member since and security are separate rows; the five plan cards have one size; plan, password and profile buttons are at least 44 px high on touch and 38 px (plans) with a mouse. The notification text is no longer squeezed on a narrow phone.
- Tests: `tests/browser_account_fallback_page.py`: reached through Upgrade without a payment link, five levels at 360, 390, 768, 1280 and 1440 px.
- Not changed: payment links, prices, levels, access rules, text.
- Risk: low. Rollback: revert this commit.
