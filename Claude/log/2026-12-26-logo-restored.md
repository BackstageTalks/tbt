# Original BlinQ logo restored

- Owner's request: the racket net changed in #2693 is reverted. `web/assets/blinq_logo.svg` is byte-identical to the file before #2693, and the startup drawing in `web/index.html` is the original one again. The `?v=3` parameter makes browsers drop the cached drawing.
- Everything else from #2693 stays.

## Tests

- `test_web_logo_asset_contract.py` and the change-log check.

## Risk

- None beyond the drawing itself.

## Rollback

- Revert this commit and deploy.
