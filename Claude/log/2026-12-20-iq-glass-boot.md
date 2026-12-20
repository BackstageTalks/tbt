# Shared transparent iQ loader

Both startup modes use the same transparent tennis animation inside a thin outline. The page backdrop continues through the frame without tint or blur. The caption cycles through one, two and three dots without changing its width. Reduced motion uses a still and fixed dots. The PWA manifest requests the existing dark green with a transparent 512 px iQ icon in place of the old blue splash and black tile. Application startup timing is unchanged.

Local checks passed in Chrome 158 across 10 browser viewport sizes and two standalone window sizes in both motion modes. Verified dot steps, selected sources, no duplicate backdrop and login dismissal. The Android install browser fixture passed with a process-local WebP MIME registration on Windows. The repository audit, Node UI contract and 75 targeted Python tests passed. Before and after captures were reviewed locally.

An existing installation can retain the old system launch screen until its manifest refreshes. Physical Android launch has not been tested. Revert this PR and redeploy to restore the prior assets and launch settings together.
