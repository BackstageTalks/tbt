# Web update banner

Compare the running install script's stamped deployment ID with the public deployment marker on resume, reconnect, BFCache restore and every 15 minutes while visible. No launch request, minimum one minute between normal checks, eight-second timeout. Reload only on user action. Dismissal is per deployment in this tab. The Android package is unchanged.

Chrome and Playwright WebKit simulated a live deployment, dismissal, later release and one-click reload retaining the URL and local storage. Chrome also passed Android install, iOS hint/offline, push and static-cache checks. Screenshots use the public login with local assets and a simulated marker. No physical device testing.

Risk: any deployment with a different SHA can prompt, including backend-only changes. Reload discards unsaved form edits. Revert this PR to remove the prompt and its CI check.
