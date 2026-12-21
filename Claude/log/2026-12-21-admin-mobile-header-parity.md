# BlinQ · shared mobile Admin header
- Admin now shares both existing member header surfaces: dark glass at phone sizes and the existing mobile gradient on wider views.
- Drop the old inset action-box border and spacing; align navigation and actions vertically in 44 CSS px slots, with the original icons and badges. Retain all original controls, entitlement, hidden attributes and existing desktop layout.
- Scope only the upper header. The Admin subsection selector and Accounts content are out of scope.
- Browser gate adds checks for surface parity, 44 px-high aligned targets, preserved visibility and no overflow in Admin. Screenshots are from exact CSS on synthetic header markup with invented avatar/notification data; not a production or physical device test.
- Rollback: revert this PR together with its CSS URL versions. No JS, navigation, permissions, predictions, KPI, or production configuration changes.
- Keep the member visual/court stylesheets unchanged. The Admin header owns its matching surface in its scoped mobile rules, so disabling the public court stylesheet leaves Admin unchanged. No change to the isolation test.
