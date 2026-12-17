"""Real handler -> real app.js: member cards must equal the Admin home cards.

Runs only where Chromium and Playwright exist; the browser release gate
(browser_admin_dashboard_setting.py) executes it in CI.
"""
import os

import pytest

sync_api = pytest.importorskip("playwright.sync_api")
from browser_runtime_r43 import ORIGIN, browser_path
from browser_admin_dashboard_setting import route_request
from test_shared_home_kpis_2422 import SHARED, _results, world  # noqa: F401
from test_dashboard_kpi_request_memo_20261115 import NOW

BROWSER = os.getenv("BLINQ_BROWSER") or browser_path()
pytestmark = pytest.mark.skipif(not BROWSER, reason="Chromium is not installed")

RENDER = """([feed, dashboard]) => {
  const h = dashboardHarness;
  h.state.feed = feed;
  Object.assign(h.state.ui.dashboard, {kpi_period_visibility: [true, true, true, true]}, dashboard);
  h.renderDashboardKpis();
  return [...document.querySelectorAll('#dashboardKpis article')].map(e => e.textContent);
}"""


def _offers(source):
    base = source["top_daily_picks"]
    yield "full", lambda: None
    yield "unknown surface", lambda: base[0].update(surface="unknown")
    yield "court surface only", lambda: base[0].update(surface="", court_surface="clay")
    yield "nested odds", lambda: base[0].update(odds=None, betting={"odds": 1.91})
    yield "text odds", lambda: base[0].update(odds="1.75")
    yield "single", lambda: base.__delitem__(slice(1, None))
    yield "also value", lambda: source.update(value_picks=[dict(base[0])])
    yield "none", lambda: source.update(top_daily_picks=[], value_picks=[])


@pytest.mark.parametrize("width", (390, 1440))
def test_rendered_member_cards_equal_rendered_admin_cards(world, width):  # noqa: F811
    world.archive = _results(40, 11, NOW)
    seen = set()
    with sync_api.sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True, executable_path=BROWSER)
        try:
            page = browser.new_page(viewport={"width": width, "height": 900})
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.route("**/*", route_request)
            page.goto(ORIGIN + "/index.html?lang=sk", wait_until="networkidle")
            page.wait_for_function("window.dashboardHarness && dashboardHarness.state.ui")
            for name, change in _offers(world.source):
                change()
                for tail in ([{"metric": "auto_success", "period": "auto"}, {"metric": "results_roi", "period": "30"}],
                             [{"metric": "model_success", "period": "auto"}, {"metric": "yield_units", "period": "7"}]):
                    cards = [{"metric": "today_picks", "period": "today"},
                             {"metric": "avg_odds", "period": "today"}, *tail]
                    world.config["dashboard"]["kpi_cards"] = cards
                    dashboard = {"kpi_cards": cards}
                    admin = page.evaluate(RENDER, [world.get("admin")[1], dashboard])
                    assert len(admin) == 4
                    for plan in SHARED:
                        member = page.evaluate(RENDER, [world.get(plan)[1], dashboard])
                        assert member == admin, (name, plan, member, admin)
                    seen.add(admin[1])
            assert len(seen) >= 4 and any("—" in text for text in seen), seen
            assert not errors
        finally:
            browser.close()
