# Match detail response identity and quote timestamp

- Exact published app source replay: a late success could repaint another match or projection, and a late error could update another detail. Apply results and errors only to the same visible detail. Reopening the same row still uses its existing request.
- The standalone pre-match quote uses a neutral verified label and displays its stored time. Price, source, permissions, model and KPI unchanged.
- Exact assembled candidate: frontend runtime contract (five response scenarios), match-detail CLV tests in UTC and Europe/Bratislava, and UI regression passed offline. No production or provider action. Rollback: revert this web/UI change only.


Review #2409 · Rebased on 594139874. Retain late-response and quote identity regression tests. CI pending on this revision. Risk: integration regressions. Rollback: restore ed1f7cceb6257efbde64fd58a055940ff352d6bb after checking branch head.
