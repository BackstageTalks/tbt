# 2026-12-24: Deploy the handball logos of #2657

**Change:** none in the web. #2657 was merged without `[ui-hotfix-deploy]` in the commit title, so its files did not reach the site. This merge carries the tag and publishes them.
**Lesson:** a squash of one commit takes the title of the commit, not of the pull request. Set `commit_title` with the tag.
**Tests:** those of #2657. **Risk:** none beyond #2657. **Rollback:** revert #2657 with the tag.
