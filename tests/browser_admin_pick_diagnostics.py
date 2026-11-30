"""Deterministic local Chromium checks for the admin diagnostics cards."""
import json
from urllib.parse import urlparse

from playwright.sync_api import sync_playwright
from browser_runtime_r43 import WEB, ORIGIN, static_route, browser_path


def check_width(browser, width):
    page = browser.new_page(viewport={"width": width, "height": 900})
    errors = []
    page.on("pageerror", lambda exc: errors.append(str(exc)))

    def handle(route):
        path = urlparse(route.request.url).path
        if path == "/app.js":
            source = (WEB / "app.js").read_text()
            source = source.replace("  boot();", "  window.pickHarness={state,renderAdminRoute,wireAdmin};\n  boot();")
            route.fulfill(content_type="application/javascript", body=source)
        elif path == "/auth.js":
            source = (WEB / "auth.js").read_text()
            # Replace only the session fixture; use the real authenticated wrapper and UI.
            source = source.replace("async function adminPickDiagnostics() {\n    const s = await restore();",
                                    "async function adminPickDiagnostics() {\n    const s = {access_token:'fixture-admin'};")
            route.fulfill(content_type="application/javascript", body=source)
        elif path == "/api/v1/admin/pick-diagnostics":
            assert route.request.method == "GET"
            assert route.request.headers["x-blinq-access-token"] == "fixture-admin"
            route.fulfill(content_type="application/json", body=json.dumps({
                "status": "confirmed", "betting_day": "2026-11-30", "items": [
                    {"section": "TOP", "competition": "Challenger", "players": ["A <script>", "B"],
                     "selection": "A", "display_probability": .619, "raw_probability": .64, "depth": .85,
                     "tier": "sports_0.60", "signals": [{"label": "Forma", "selected_side": True}]},
                    {"section": "VALUE", "competition": "ATP", "players": ["C", "D"], "selection": "D",
                     "two_way_odds_gap": .104, "model_inputs": {"surface_elo_diff": 0.215, "rank": None},
                     "selector": {"section_priority": ["value", "top_daily"],
                                  "rule": {"applied_min_probability": .6, "min_odds_inclusive": False}}},
                ],
            }))
        else:
            static_route(route)

    page.route("**/*", handle)
    page.goto(ORIGIN + "/index.html?lang=sk", wait_until="networkidle")
    page.wait_for_function("window.pickHarness && pickHarness.state.ui")
    page.evaluate("""() => {
       document.querySelector('#bootSplash')?.remove();
       document.querySelector('#cookieConsent')?.remove();
       document.querySelectorAll('dialog[open]').forEach(d=>d.close());
       document.querySelector('#appShell').hidden=false;
       const host=document.querySelector('#routePanel');host.hidden=false;
       document.body.classList.remove('blinq-home');document.body.classList.add('blinq-admin');
       const {state,renderAdminRoute,wireAdmin}=pickHarness;
       state.route='admin';state.adminTab='layout';state.adminPlan='elite';
       state.feed={...(state.feed||{}),account:{is_admin:true,id:'fixture'}};
       host.innerHTML=renderAdminRoute();wireAdmin();
    }""")
    if width <= 900:
        page.locator('[data-admin-tab-select]').select_option('pickdiagnostics')
    else:
        page.locator('[data-admin-tab="pickdiagnostics"]').click()
    top, value = page.locator(".admin-pick-card").nth(0), page.locator(".admin-pick-card").nth(1)
    top.locator(":scope > summary").wait_for()
    assert "61,9" in top.locator(":scope > summary").inner_text()
    top.locator(":scope > summary").press("Enter")
    assert top.get_by_text("Čo ukázal model").is_visible()
    assert top.get_by_text("A <script> – B", exact=True).is_visible()
    value.locator(":scope > summary").click()
    assert "10,4" in value.inner_text()
    assert "60,0" in value.inner_text()
    assert "Presné vstupy" in top.inner_text()
    value.get_by_text("Pôvodné vstupy modelu (2)", exact=True).click()
    assert value.get_by_text("surface_elo_diff", exact=True).is_visible()
    assert value.get_by_text("0.215", exact=True).is_visible()
    assert value.get_by_text("Nedostupné", exact=True).last.is_visible()
    assert not page.locator(".admin-save-bar").count()
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1")
    assert not errors, errors
    page.close()


if __name__ == "__main__":
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True, executable_path=browser_path())
        for width in (320, 390, 1440):
            check_width(browser, width)
            print(f"Admin pick diagnostics {width}px: PASS")
        browser.close()
