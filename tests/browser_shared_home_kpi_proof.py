"""Exercise the existing home renderer and a synthetic scalar-only TODAY projection."""
import os
from urllib.parse import urlparse

from playwright.sync_api import sync_playwright
from browser_admin_dashboard_setting import WEB, ORIGIN, browser_path, static_route


def fixture(route):
    if urlparse(route.request.url).path != "/app.js":
        return static_route(route)
    js = (WEB / "app.js").read_text()
    # Preview only: keep the real labels, order, rounding, and caption logic.
    js = js.replace("value=String(totalToday);", "value=String(window.shared ? historical : totalToday);")
    js = js.replace("period==='today'?avgOdds:historical", "period==='today'&&!window.shared?avgOdds:historical")
    js = js.replace("  boot();", "  window.homeProof={state,renderDashboardKpis};\n  boot();")
    route.fulfill(content_type="application/javascript", body=js)


with sync_playwright() as playwright:
    browser = playwright.chromium.launch(executable_path=os.getenv("BLINQ_BROWSER") or browser_path())
    for width in (390, 1440):
        page = browser.new_page(viewport={"width": width, "height": 950})
        page.route("**/*", fixture)
        page.goto(ORIGIN + "/index.html?lang=sk", wait_until="networkidle")
        page.wait_for_function("window.homeProof && homeProof.state.ui")
        render = """({admin,shared})=>{
          window.shared=shared;
          const h=homeProof, row={surface:'hard',odds:1.9};
          h.state.ui.dashboard.kpi_cards=[
            {metric:'today_picks',period:'today'}, {metric:'avg_odds',period:'today'},
            {metric:'results_success',period:'all'}, {metric:'results_roi',period:'all'}];
          h.state.ui.dashboard.fourth_card_enabled=true;
          h.state.feed={account:{is_admin:admin,role:admin?'admin':'member',plan:admin?'admin':'rookie'},
            entitlements:{daily_pick_count:1,member_daily_pick_count:admin?1:0},
            daily_picks:admin?[row]:[],results:[],
            dashboard_kpi_cards:h.state.ui.dashboard.kpi_cards.map((c,i)=>({...c,
              value:(shared?[1,1.9,1,.9]:admin?[null,null,1,.9]:[null,null,null,null])[i]}))};
          h.renderDashboardKpis();
          return Array.from(document.querySelectorAll('#dashboardKpis article'),e=>e.textContent);
        }"""
        admin = page.evaluate(render, {"admin": True, "shared": False})
        personal = page.evaluate(render, {"admin": False, "shared": False})
        shared = page.evaluate(render, {"admin": False, "shared": True})
        assert len(admin) == 4 and personal != admin and shared == admin
        assert page.evaluate("homeProof.state.feed.daily_picks.length===0 && homeProof.state.feed.results.length===0")
        page.close()
    browser.close()
