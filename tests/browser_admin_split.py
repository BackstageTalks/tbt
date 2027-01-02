"""Exercise the staged bundle, with all network traffic intercepted."""
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
from urllib.parse import urlparse

from playwright.sync_api import sync_playwright
import browser_runtime_r43 as runtime
from split_admin import split_admin


def check(browser, admin):
    page = browser.new_page(viewport={"width": 1440, "height": 900})
    seen, errors = set(), []
    page.on("pageerror", lambda exc: errors.append(str(exc)))
    page.on("console", lambda m: errors.append(m.text) if m.text.startswith("Admin UI") else None)
    assets = {"/admin-panel.js", "/admin-csv-export.js", "/telegram-admin.css", "/admin-quotas.js"}

    def route(req):
        path = urlparse(req.request.url).path
        if path in assets:
            seen.add(path)
        if path == "/app.js":
            source = (runtime.WEB / "app.js").read_text(encoding="utf-8")
            assert source.count("  boot();") == 1
            req.fulfill(content_type="application/javascript", body=source.replace(
                "  boot();", "  window.splitTest={state,openAdmin,dashboardKpiSettings,dashboardKpiCaptionSettings,statsExcludedSections}; boot();"))
        else:
            runtime.static_route(req)

    page.route("**/*", route)
    page.goto(runtime.ORIGIN + "/index.html?lang=sk", wait_until="networkidle")
    page.wait_for_function("window.splitTest && splitTest.state.ui")
    assert not seen
    page.evaluate("""admin => {
        const s=splitTest.state;
        s.feed={...s.feed,account:{is_admin:admin}};
        s.route='admin'; s.adminTab='layout'; s.adminPlan='elite';
        s.adminLayoutView='access'; s.uiStorageAvailable=false;
        s.adminInsights=[]; s.adminInfoResults=[]; s.adminLiveResults=[];
        s.adminHistoryRetention={info:0,comeback:0,set2:0};
        splitTest.openAdmin(document.getElementById('routePanel'));
    }""", admin)
    if admin:
        sel = "#routePanel [data-admin-tab]"
        page.wait_for_selector(sel, state="attached")
        tabs = page.locator(sel).evaluate_all("els => els.map(e=>e.dataset.adminTab)")
        assert {"accounts", "layout", "insights"} <= set(tabs)
        for tab in dict.fromkeys(tabs):
            # Like the admin navigation fixture, isolate each render from the
            # preceding tab's asynchronous account and telemetry callbacks.
            active = page.evaluate("""tab => {
                const h = splitTest, host = document.getElementById('routePanel');
                h.state.adminTab = tab;
                if (tab === 'dashboard') {
                    const d = h.state.ui.dashboard;
                    d.kpi_cards = [{metric:'results_roi',period:'30'}];
                    d.daily_hub = {...d.daily_hub,tabs:{...d.daily_hub?.tabs,ace:{enabled:true,exclude_from_stats:true}}};
                    const cards=h.dashboardKpiSettings();
                    h.state.feed.dashboard_kpi_config={
                        cards,captions:h.dashboardKpiCaptionSettings(),
                        fourth_card_enabled:d.fourth_card_enabled!==false,
                        shared_home_kpis:d.shared_home_kpis===true,
                        excluded_sections:[...h.statsExcludedSections()].sort()
                    };
                    h.state.feed.dashboard_kpi_cards=cards.map(card=>({...card,value:0,sample:12}));
                }
                h.openAdmin(host);
                return {tab:host.querySelector('[data-admin-tab].active')?.dataset.adminTab,
                        panel:!!host.querySelector('.admin-workarea'),
                        wired:typeof host.onclick === 'function'};
            }""", tab)
            assert active == {"tab": tab, "panel": True, "wired": True}, (tab, active, errors)
            if tab == "dashboard":
                assert page.locator('[data-admin-kpi-preview="0"]').inner_text() == "0.0%"
            if tab == "ttpage":  # the handler must work with the bindings passed to the module
                page.locator("[data-admin-tt-card=daily][data-admin-tt-plan=elite]").evaluate(
                    "n=>{n.value='3';n.dispatchEvent(new Event('change',{bubbles:true}));}")
                assert page.locator("[data-admin-tt-card=daily][data-admin-tt-plan=elite]").input_value() == "3"
            if tab == "panel":
                page.locator("[data-admin-panel=lock][data-admin-panel-id=live][data-admin-panel-plan=elite]").evaluate("n=>n.click()")
                page.locator("[data-admin-panel=right][data-admin-panel-id=live][data-admin-panel-plan=elite]").evaluate("n=>n.click()")
                rule = page.evaluate("splitTest.state.ui.dashboard.mobile_panel.elite")
                assert rule == {"order": ["tennis", "upgrade", "live", "tt", "hb", "info", "projects", "results", "bracket", "compare"], "hidden": [], "locked": ["live"]}, rule
                # Every level draws its list, notes and padlocks with the bindings of the separate module.
                drawn = page.evaluate("""()=>{const s=splitTest.state,host=document.getElementById('routePanel'),out={};
                    for(const plan of ['expired','rookie','pro','elite','legend','goat']){s.adminPlan=plan;splitTest.openAdmin(host);
                        const shown=host.querySelector('[data-admin-panel-preview]')?.dataset.adminPanelPreview;
                        if(shown!==plan)throw new Error(`Panel for ${plan} shows ${shown}`);
                        out[plan]=[...host.querySelectorAll('[data-admin-panel-item]')].filter(n=>host.querySelector(`[data-admin-panel-icon="${n.dataset.adminPanelItem}"] .admin-panel-padlock`)).map(n=>n.querySelector('small').textContent);}
                    s.adminPlan='elite';splitTest.openAdmin(host);return out;}""")
                assert any(drawn.values()), drawn
                assert all(text.startswith("So zámkom, ") for texts in drawn.values() for text in texts), drawn
            if tab == "ttkpi":
                page.locator("[data-admin-tt=kpi-metric][data-admin-tt-index='3']").evaluate(
                    "n=>{n.value='units';n.dispatchEvent(new Event('change',{bubbles:true}));}")
                assert page.locator("[data-admin-tt=kpi-metric][data-admin-tt-index='3']").input_value() == "units"
    page.wait_for_load_state("networkidle")
    assert seen == (assets if admin else set()), seen
    assert not errors, errors
    page.close()


if __name__ == "__main__":
    with TemporaryDirectory() as tmp, sync_playwright() as pw:
        runtime.WEB = shutil.copytree(runtime.WEB, Path(tmp) / "web")
        split_admin(runtime.WEB)
        browser = pw.chromium.launch(headless=True, executable_path=runtime.browser_path())
        for admin in (False, True):
            check(browser, admin)
        browser.close()
