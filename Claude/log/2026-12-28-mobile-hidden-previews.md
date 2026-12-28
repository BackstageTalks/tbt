# Skip hidden dashboard previews

Partial client-side work for #2422. Two guards skip duplicate legacy carousel and result preview construction inside the hidden runtime hooks. They leave the active hub, KPI computations, feed contract, access checks, detail view and Results route intact. No claim of reduced server payload.

Node syntax check and node tests/mobile_hidden_previews.cjs passed on 7097a16 plus this diff. On main the same three-pick fixture builds three hidden cards. With these changes it builds zero and still reports three. Outside the hidden container all three still render.

**Keep as draft.** Five cold Chromium contexts per version on the synthetic Elite offer, 390 px, 4x CPU, 9/1.5 Mbps, 60 ms latency. The candidate did not meet the LCP target and showed no measured speedup. Host variation was high, so this is not proof of a causal slowdown.

| Median | 7097a16 | 6c9ea4b |
|---|---:|---:|
| LCP (ms) | 2997.7 | 3308 |
| CLS | 0.00001204 | 0.00001482 |
| Profile click (ms, lab INP proxy) | 136 | 192 |
| JS (encoded B) | 401113 | 401310 |
| CSS (encoded B) | 229374 | 229374 |
| Images (encoded B) | 418470 | 418470 |
| Synthetic feed (encoded B) | 661 | 661 |

The original empty entitlements fixture rendered no offer. Both builds now assert 10 rendered cards. The separate isolation check observed identical card text and KPI text, one feed and no history or intelligence request during initial render, then match intelligence upon opening a detail. The deferred background preload of today's results remains unchanged. This test does not measure live server bytes or field INP. Physical phone NEOVERENÉ.

Reproduce with `python tests/browser_mobile_offer_bench.py /path/to/baseline/web web` and `python tests/browser_offer_isolation.py /path/to/baseline/web web`. Raw samples and screenshots in `docs/review/mobile-boot/`.

Risk includes integrations reading legacy DOM or changed visibility. Revert this PR to restore both preview renderers.
