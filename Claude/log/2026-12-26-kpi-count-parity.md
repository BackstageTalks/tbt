# KPI parity and accessible prediction counts (#2684)

**Change:** Match the saved, normalized dashboard KPI configuration and read the published scalar, including null and zero, in the Admin preview. Unsaved drafts and membership preview remain local previews. Existing methodology, periods, selection, access rules, CDB and model are unchanged. Display counts have localized accessible parent labels; hidden or locked counts are not exposed.

**Evidence:** The previous exact code revision `207af3450f28b9dc59eecdcdb954bdb22678e920` had all six original normalized diffs preserved against main `d35e4e59e891984c1851d5971e6ac5bdcc30a7c6`; browser-inclusive CI 51914591639 passed. Codex review requested this missing change note; no code change in this follow-up. New head CI and exact review are pending, and production parity is not yet verified.

**Risk:** UI display could diverge during an unsaved draft or membership preview; preserve existing local behavior and account-specific permissions. No model or canonical data mutation.

**Rollback:** Revert the exact squash merge if release verification fails; verify preceding dashboard assets and saved config. No CDB restoration required.

**Follow-up after #2693:** Codex reproduced `statsExcludedSections` missing from the deployed Admin split's explicit bindings. Added that one binding and regression coverage for matching saved metadata with an excluded market and zero ROI; direct staged-module regression reproduced the failure before and passed after. Browser staging fixture now exercises the dashboard with matching publication metadata. No KPI methodology change.
