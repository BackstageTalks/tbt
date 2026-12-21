# Telegram queue diagnostics (#2300)

The daily queue now records a verified snapshot with zero eligible groups separately from a missing snapshot or busy writer. Both gates still run first. The same nonzero exit keeps the existing 60-second retry and handoff. No selection, reservation, message or delivery changes.

The four offline Telegram suites (daily cron, exact fence, final source and more aces) passed 53 tests on a56512fd plus this change. A synthetic execution of the workflow snippet covers empty, eligible and busy conditions. No production dispatch. Check the first natural empty tick after merge. Revert this commit to restore the previous error wording.
