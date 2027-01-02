# Morning offer readback

The existing 06:30 check retries the internal GET after 10 and 30 seconds on transient or incomplete responses. Permanent client errors and rate limiting stop immediately. Every visible TOP or VALUE section needs its own confirmation. A genuinely empty offer now fails the alarm after retries. A qualifying alternative section remains sufficient if TOP and VALUE are both empty. No paid refresh, dispatch, or changes to publishing and scheduling.

13 local tests passed, including delayed recovery and bounded 403/429/503 paths. Risk: an intentionally empty slate will alert. A failed run does not establish that notifications were delivered. Revert this PR for the previous warning-only empty offer policy.
