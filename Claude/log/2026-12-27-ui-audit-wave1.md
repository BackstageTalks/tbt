# UI audit #2719: first wave of fixes

- Change: solid sticky tabs and complete ACE values in match detail; offline status in the footer; readable empty offer; Telegram card without a link; cookie notice usable on the sign-in screen; one description per plan and no sideways scroll in Upgrade; finger-sized close and plan buttons in Profile; focus, contrast and disabled button in Results; table tennis and handball bubble closes when focus leaves.
- Findings covered: P1-01, P1-02, P1-04, P1-05, P2-01, P2-02, P2-07, P2-09, P2-12, P2-15 to P2-18, P2-25, P3-06; partly P2-06, P2-11, P3-03. P1-03 and the Admin findings are not included.
- Evidence: `tests/browser_ui_audit_wave1.py` passes at 360, 390 and 1280 px with synthetic data. No physical phone and no real account checked.
- Behaviour: the longer plan text from Admin is shown only when the short one is empty.
- Risk: low; display only. No model, data, permission or API change.
- Rollback: revert this commit.
