# 2026-12-22: match status no longer prints member picks

**Why:** the ten-minute job printed the whole worker response, about 485 KB, into the log of this public repository. It includes the issued picks of the current and previous betting days. Seen in run 51114723155 (29 issued rows).
**Change:** the log keeps top-level counters, flags and provider errors. A failed request still fails the job. A GitHub 503 while dispatching the watchdog no longer turns a good settlement red; the next tick repeats it.
**Unchanged:** worker, settlement, storage, provider calls.
**Evidence:** offline test runs the real step against a local server for success, HTTP 503 and a non-JSON body.
**Open:** older run logs still hold the responses until GitHub expires them; deleting them is the owner's decision.
**Risk:** less detail in the log; the full state stays in Azure. **Rollback:** revert the PR.
