# Skip hidden dashboard previews

Partial client-side work for #2422. Two guards skip duplicate legacy carousel and result preview construction inside the hidden runtime hooks. They leave the active hub, KPI computations, feed contract, access checks, detail view and Results route intact. No claim of reduced server payload.

Node syntax check and node tests/mobile_hidden_previews.cjs passed on 7097a16 plus this diff. On main the same three-pick fixture builds three hidden cards. With these changes it builds zero and still reports three. Outside the hidden container all three still render.

The local Chromium binary is missing. Browser metrics and screenshots have not been verified. Reproduce in a browser-enabled checkout with python tests/browser_mobile_offer_bench.py /path/to/baseline/web web. Compare five fresh contexts at 390 px, 4x CPU, 9/1.5 Mbps and 60 ms. LCP and a single profile interaction proxy for INP are in ms, CLS is unitless and resource sizes are encoded body bytes. The feed is synthetic. Physical phone NEOVERENÉ.

Risk includes integrations reading legacy DOM or changed visibility. Revert this PR to restore both preview renderers.
