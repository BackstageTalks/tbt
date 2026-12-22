## Daily hub TT
TT after VALUE opens the same table with the TTBT daily TOP 3 and TOP 5 groups. Tennis banner and KPIs unchanged. Five display rows cached in a private blob independent of the tennis feed. Only the TTBT main display workflow may write via GitHub OIDC. Reads require a verified active member.
Browser fixture tested at 390 and 1440 pixels, eight rendered rows, detail, no bookmaker name, return to tennis. Deployment and live readback pending.
Risk: missing daily cache results in an empty tab. Roll back by reverting this PR and disabling the TTBT display workflow.
