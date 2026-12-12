# BlinQ v5.5 — static asset links

This patch intentionally links repository-owned visual assets without embedding or modifying the image files themselves.

## Linked assets

- `/assets/blinq_favi.png` — favicon
- `/assets/blinq_background.png` — dashboard background layer
- `/assets/missing_foto_m.webp` — ATP player-photo fallback
- `/assets/missing_foto_w.webp` — WTA player-photo fallback
- ROOKIE → `/assets/bronze.webp`
- PRO → `/assets/silver.webp`
- ELITE → `/assets/gold.webp`
- LEGEND → `/assets/platinum.webp`
- GOAT → `/assets/diamond.webp`

Member artwork follows effective membership. It never grants access.

Player cards prefer a real cached `/assets/players/...` photo. If none is available, ATP/WTA uses the corresponding repository fallback image. If the fallback itself cannot load, the UI falls back to initials.

The filenames are the stable contract. The image contents can be replaced later without code changes.
