# Retry own CDB lock cleanup across GitHub quota reset

Run 50758336494 could not confirm release after an explicit rate refusal. The cleanup job now allows one 65-minute retry window inside a 70-minute timeout. Reuse the shared GitHub client, verify manifest and asset digests, re-read the exact tag after verification, provide ownership evidence for rate-limited deletion, and check removal. Never delete another run's lock. Missing or inconsistent evidence still blocks cleanup.

31 offline lock tests passed on e5d52efa plus this change, including a simulated 20-minute reset and changed lock. The private release metadata matched all manifest entries during separate read-only inspection. No production recovery or dispatch performed by this change.

A prolonged outage can still leave a lock. A longer cleanup can consume runner time and delay writers. The existing API lacks an atomic conditional ref delete. Revert this commit to restore the prior cleanup behavior.

22 Dec follow-up after run 51008548847. Also bound the binary manifest request to the same recovery window. Retry only explicit API throttling. After the wait check the exact tag SHA and restart from release metadata. A permission failure, excessive wait or mismatch retains the lock. The 27 offline lock tests passed, including a simulated reset during binary download. Read-only validation against the private release confirmed all 135 listed assets.
