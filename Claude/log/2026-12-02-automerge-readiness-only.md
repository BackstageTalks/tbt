# Claude/Codex PRs: readiness summary only, never auto-merge

**Change:** `.github/workflows/claude-codex-auto-merge.yml` no longer calls `enablePullRequestAutoMerge`. Per the owner decision, every merge needs explicit owner/tech-lead confirmation. The workflow now (a) disables auto-merge if it is enabled on a claude/* or codex/* PR and (b) writes a job summary with head SHA, draft status, `hold` label, auto-merge status and protected paths hit. It still uses `pull_request_target` only for API calls (PR code is never checked out or run), with `contents: read` and `pull-requests: read`. Falls back to `github.token` if `AUTOMERGE_TOKEN` is absent. Supersedes #2013.

**Tests:** no workflow tests exist in `tests/`; YAML parsed locally; `scripts/check_claude_change_log.py origin/main HEAD` passed.

**Risk:** PRs no longer merge on their own; owner merges manually.

**Rollback:** revert this PR.
