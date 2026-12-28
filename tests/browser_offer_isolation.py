"""Compare the active offer, metrics and request ordering using synthetic data."""
from browser_mobile_offer_bench import build_feed, server, INIT
from playwright.sync_api import sync_playwright
from pathlib import Path
from urllib.parse import urlsplit
import os
import sys


def check(browser, directory, fixture):
    with server(Path(directory).resolve(), fixture) as http:
        try:
            page = browser.new_page(viewport={"width": 390, "height": 844}, is_mobile=True)
            requests = []
            page.on("request", lambda r: requests.append(urlsplit(r.url).path))
            page.add_init_script(INIT)
            page.goto(f"http://127.0.0.1:{http.server_port}/?lang=sk")
            page.locator("#bootSplash").wait_for(state="hidden")
            rows = page.locator("#dailyHubBody tr[data-hub-event]")
            rows.first.wait_for(state="visible")
            snapshot = (rows.all_inner_texts(), page.locator("#dashboardKpis").inner_text())
            print(directory, rows.count(), snapshot[1], requests.count("/api/v1/feed"))
            assert rows.count() == 10 and requests.count("/api/v1/feed") == 1
            assert "/api/v1/results" not in requests
            assert "/api/v1/match-intelligence" not in requests
            with page.expect_request("**/api/v1/match-intelligence?*", timeout=5000):
                rows.first.locator("[data-hub-detail]").click(timeout=5000)
            assert page.locator("#matchDialog").is_visible()
            page.close()
            return snapshot
        finally:
            http.shutdown()


if __name__ == "__main__":
    feed = build_feed()
    for i, card in enumerate(feed["daily_picks"]):
        card["player1"]["id"] = str(100 + i)
        card["player2"]["id"] = str(200 + i)
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.getenv("CHROMIUM_PATH"))
        assert check(browser, sys.argv[1], feed) == check(browser, sys.argv[2], feed)
        browser.close()
