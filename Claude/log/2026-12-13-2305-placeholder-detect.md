# 2026-12-13 — #2305 provider initials placeholder detection

**Change:** On load, a player photo that is a flat-colour, low-saturation image (provider "initials" placeholder, e.g. PA for Pantaratorn) is hidden so the local missing_foto_m/w fallback shows. Same-origin /assets/players only (canvas readable); any canvas error keeps the photo.
**Tests:** synthetic grey "PA" placeholder detected; both missing_foto assets not flagged; contract test added.
**Risk:** a near-monochrome real portrait could fall back to the BlinQ photo (harmless). **Rollback:** revert.
