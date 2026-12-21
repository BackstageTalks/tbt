# Quota sample on skipped CDB fills (#2440)

Run 50253801242, job 154995308856 skipped before dependency installation and
then reported an unavailable snapshot. The job suppressed the exception.
An offline reproduction without site packages raised ModuleNotFoundError
for httpx in publish() before inspecting the empty runner directory.

Import the HTTP client only for staged observations or gain. Report an empty
tick explicitly. On errors show only the exception class. Risk is confined
to telemetry. The workflow, quota, writer, and scheduling rules stay unchanged.
PR #2443 already removed the 11:00 staircase. A real scheduled collection,
quota and readback delta remain unverified.

Three offline unittest cases passed for empty temp, corrupt input and a mocked
gain-only post. No provider calls. Roll back by reverting this change.
