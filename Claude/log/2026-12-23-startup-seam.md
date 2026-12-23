# 2026-12-23: no jump between Android's startup screen and the loading screen

- **Why:** owner's phone recording: when the ball animation takes over, the logo jumps, grows and the background lights up.
- **Cause (measured in the recording, 864 x 1920):** the web logo was 6 % larger; the first frames were laid out 56 CSS px shorter (as with a browser toolbar), so the centred logo appeared about 70 px higher and then moved down; the background picture faded in at the same time.
- **Change, installed phone app only:** logo 235 px instead of 250 px, centred with `50lvh` and moved by 3.5 px, plain startup colour until the app opens.
- **Unchanged:** computers, browser tabs, ball animation and timing, Android's own startup image.
- **Risk:** low, display only. That `lvh` already has the full height in the first frames is expected but not verified on a phone. Phones with gesture navigation may keep a shift of about 10 px.
- **Evidence:** `tests/browser_startup_sequence.py`.
- **Rollback:** revert the PR.

## quieter category bar on phones

- **Why:** owner's request: the heading "Dnešné predikcie" is not needed above the categories (computers do not show it), the arrow box looked heavy, and the chosen category should show there are more on both sides.
- **Change, up to 900 px:** heading kept for screen readers only; the arrow is a small chevron without border or background (touch area 44 px high); a tapped category moves to the middle, in tennis, TT and handball.
- **Unchanged:** computers, category order, locks, swipe and the thin scroll line.
- **Risk:** low, display only. **Evidence:** `tests/browser_daily_hub_visible_count_2019.py` at 320 and 390 px. Not verified on a phone.
- **Rollback:** revert the PR.
