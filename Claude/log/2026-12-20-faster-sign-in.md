# Faster sign-in

- **Change:** the browser requests the workspace feed while the email check runs, and the first workspace load uses that one request. Activity and login statistics are written by one background thread instead of before the response.
- **Not changed:** token verification with `check_revoked=True`, server-side email verification, entitlements and feed contents. New registrations still store the profile first.
- **Tests:** auth/feed Node contracts, login metrics with a stalled writer, browser sign-in check, backend suite.
- **Risk:** a login statistic can be lost if a worker stops before its queued write; a later request from that session on another worker records it.
- **Rollback:** revert the PR.
