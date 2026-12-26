Test-only fix for CI failures after the UTC autofill cutoff. The mocked night
handover helper set the cutoff and morning-confirmation environment variables
directly; scope both within the helper, restoring existing or absent values even
on a checkpoint failure. Freeze the clock for two specific mocked transport
contracts using the existing fixture, not the live budget implementation.
Four restoration controls added; real cutoff and rollover guards unchanged.
Reproduced both CI failures on the old ordered suite after the cutoff (5 pass,
2 fail); 179 targeted tests pass after correction. No runtime or provider changes.
Rollback: revert this test-only commit.
