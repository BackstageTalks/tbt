"""Run with Python + Playwright + system Chromium. Synthetic diagnostic panel only."""
from pathlib import Path
from playwright.sync_api import sync_playwright

source = Path("web/app.js").read_text()
panel = source[source.index("  function showBootTracePanel"):source.index("  function markBootTiming")]
with sync_playwright() as playwright:
    browser = playwright.chromium.launch(executable_path="/usr/bin/chromium", args=["--no-sandbox"])
    page = browser.new_page()
    page.route("http://fixture.test/**", lambda route: route.fulfill(body="<html></html>", content_type="text/html"))
    page.goto("http://fixture.test/?blinq_boot_trace=1")
    page.add_script_tag(content="const BlinqAuth={};" + panel + """
        bootTimingProbe.addSources({__blinq_feed_source_ms:{archive:3,statuses:7,ui:1,secret:9},
          __blinq_feed_source_errors:['archive','secret']});
        bootTimingProbe.addBackendStages([['auth_verified',2],['secret',300],['access_filter',12]]);
        bootTimingProbe.report();""")
    output = page.locator("dialog pre").inner_text()
    for expected in ("archive: 3 ms (chyba)", "statuses: 7 ms", "ui: 1 ms",
                     "merge_settled_results: nedostupné", "access_filter: +10 ms"):
        assert expected in output
    assert "secret" not in output
    browser.close()
