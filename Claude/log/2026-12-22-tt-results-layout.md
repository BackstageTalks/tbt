# TT Elite Series Results layout

- Use standard BlinQ Results period control, status presentation, and responsive result cards. The missing `vs` grid item placed the opponent inside a narrow column meant for the separator.
- Prepare the async table after every filter repaint so mobile field labels and accessibility roles are attached. Keep keyboard focus on the period control. Distinguish an empty result from a failed fetch with retry.
- Keep the original result, odds and KPI computation and access controls. Add no provider calls, writes or asset requests. Multiple odds source dots stack above the value on narrower desktop layouts.
- Proof: same synthetic TT rows on the real Results route in Chromium; screenshots in `docs/evidence/2026-12-22-tt-results/`. No production account or results used.
- Risk is limited to Results presentation; revert this commit to restore the previous markup and styling.
