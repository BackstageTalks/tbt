# Sign-in: the cookie notice is a part of the card

- Findings: N1 and P2-25 of the re-audit #2722.
- Change: while the sign-in screen is open, the cookie notice stands inside the card above the form and scrolls with it. After sign-in it is the usual notice at the bottom of the page. The consent choices and their storage are unchanged.
- Tests: `tests/browser_login_cookie_notice.py`: sign-in, sign-up and password reset at 360×640, 390×844, 640×360, 768, 1280 and 1440 px and in all six languages at 360×640. The middle of every field and button is really reachable, the policy opens and closes, typed text stays.
- Not checked: physical phone, real sign-in, on-screen keyboard.
- Risk: low; position of one notice. Rollback: revert this commit.
