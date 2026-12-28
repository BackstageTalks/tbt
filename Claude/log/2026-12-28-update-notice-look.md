# Update notice: new look

- Change: the "new version" notice is a glass card with an icon, a title, a short note, a clear main button and a quiet close button. It slides in and the icon turns while the page reloads. All six languages.
- Behaviour is unchanged: opt-in reload, "Later" hides it until the next version, no forced reload.
- Test evidence: `tests/browser_web_update.py` passes at 360, 390 and 1280 px, including the safe-area case. No physical phone checked.
- Risk: low; display only. No model, data, permission or API change.
- Rollback: revert this commit.
