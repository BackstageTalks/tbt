# C-041: safe private archive failure diagnostics

- Failed operator dispatch [47520147350 / job 145674442085](https://github.com/BackstageTalks/tbt/actions/runs/47520147350/job/145674442085)
  reported only a generic GitHub request/redirect error. The log does not
  establish which request failed or the response code.
- The runner now reports only a fixed operation phase and a validated numeric
  HTTP status, or `none` if no valid status was received. Exceptions, bodies,
  headers, signed URLs and credentials never reach the public error message.
  The accepted GitHub/blob redirect hosts and credentials policy are unchanged.
- Upload remains a POST to `uploads.github.com/repos/BackstageTalks/tbt-data/releases/{id}/assets`.
  [Historical run 47403162440](https://github.com/BackstageTalks/tbt/actions/runs/47403162440/job/145286715081)
  successfully created private release assets with the same named Actions
  secret at revision 06196775; that is effective write evidence for that run,
  not proof that the current credential has not changed. No token was read.
- Local proof: 49 focused tests cover all phases, safe status extraction,
  malformed or accepted redirects, token/body redaction, pinned upload
  routing, private readback and guardrails. No new dispatch or artifact write.
- Rollback: revert diagnostic code only. Keep the public source and any
  private draft unchanged; an operator may retry after required CI/review.
