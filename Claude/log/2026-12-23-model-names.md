# Admin: release name for every model version

- **Why:** since 7.2.3 went to production (run 51273910558) Admin showed the raw version `v7.2.3-v201-…`; only 7.2.1 had a short name.
- **Change:** Model Lab and the calibration cards derive "BlinQ x.y.z" from the stored version, for production and shadow. 7.2.1 is no longer labelled as the current priority in the training choice.
- **Unchanged:** models, picks, API, the public footer (it already reads the version from the offer).
- **Evidence:** the Node tests of Model Lab and training. **Rollback:** revert the PR.
