# Header logo with 12 strings

- Owner's request: large logos keep the original net of 18 strings, the small one in the header gets fewer, so the net does not merge into a grey patch. 12, 14 and 16 were compared at 64 to 126 px on ordinary and phone screens; 12 is the only one that stays readable at 64 and 80 px.
- New `web/assets/blinq_logo_small.svg` is the original drawing with 12 wider-spaced strings; the header and the mobile menu that copies its image use it. Login, startup, backgrounds and e-mails keep `blinq_logo.svg`.

## Tests

- `test_web_logo_asset_contract.py` checks that the two files differ only in the strings; `browser_mobile_header` expects the new file.

## Risk

- None beyond the drawing itself.

## Rollback

- Revert this commit and deploy.
