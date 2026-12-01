"""Member interactions on existing draw/status fixtures without any external network."""
import os
from pathlib import Path
from urllib.parse import urlparse

from playwright.sync_api import sync_playwright
from browser_runtime_r43 import ORIGIN, WEB, browser_path, static_route


def route_request(route):
    parsed = urlparse(route.request.url)
    if parsed.netloc != "blinq.test":
        route.abort()
        return
    if parsed.path != "/app.js":
        static_route(route)
        return
    source = (WEB / "app.js").read_text(encoding="utf-8")
    route.fulfill(content_type="application/javascript", body=source.replace(
        "  boot();", "  window.uxTest={state,renderDailyHub,renderRoute};\n  boot();",
    ))


def main():
    with sync_playwright() as pw:
        capture = Path(os.environ["BLINQ_UX_SCREENSHOTS"]) if os.getenv("BLINQ_UX_SCREENSHOTS") else None
        if capture:
            capture.mkdir(parents=True, exist_ok=True)
        for width, height in ((320, 640), (390, 844), (1440, 900)):
            if os.getenv("BLINQ_UX_WIDTH") not in (None, str(width)):
                continue
            browser = pw.chromium.launch(headless=True, executable_path=browser_path(),
                                        args=["--disable-gpu"])
            context = browser.new_context(viewport={"width": width, "height": height},
                                          has_touch=width < 600, is_mobile=width < 600,
                                          reduced_motion="reduce")
            page = context.new_page()
            page.set_default_timeout(6000)
            page.route("**/*", route_request)
            page.goto(ORIGIN + "/index.html?lang=sk", wait_until="networkidle")
            page.wait_for_function("window.uxTest?.state?.ui?.dashboard")
            page.evaluate("""() => {
                const {state:s,renderDailyHub}=uxTest;
                document.querySelectorAll('dialog[open]').forEach(x=>x.close());
                document.querySelector('#bootSplash')?.remove();
                document.querySelector('#cookieConsent')?.remove();
                document.querySelector('#appShell').hidden=false;
                document.querySelector('#predictionsView').hidden=false;
                document.querySelector('#routePanel').hidden=true;
                document.body.classList.add('blinq-home');
                const entitlement=(count)=>({visible_picks:'ALL',blur_remaining:false,
                    enabled:true,see_all:true,returned:count,total:count,display_state:'active',slot_states:[]});
                const game={event_id:'synthetic-fixture',scheduled_at:new Date(Date.now()+7200000).toISOString(),
                    player1:{id:'qa1',name:'Alexandra Sample'},player2:{id:'qa2',name:'Sofia Fixture'},
                    tour:'WTA',tournament:'BlinQ Test',surface:'hard',selection_id:'qa1',market:'match_winner',
                    odds:1.75,probability:.73,betting:{market:'match_winner',odds:1.75,
                      selection_id:'qa1',selection:'Alexandra Sample'}};
                s.route='predictions';s.dailyHubTab='daily';s.dashboardSearch='';
                s.feed={ready:true,stale:false,account:{plan:'pro',status:'active'},upcoming:[],results:[],
                    daily_picks:[game],top_daily_picks:[game],value_picks:[],
                    entitlements:{plan:'pro',sections:Object.fromEntries(
                      ['daily','prime','value','ace','ace_winner','double_faults','doubles','sets','games']
                      .map(tab=>[tab,entitlement(tab==='daily'?1:0)]))}};
                renderDailyHub();
            }""")
            cue = page.locator("#dailyHubMoreTabs")
            if capture:
                page.wait_for_timeout(120)
                page.screenshot(path=capture / f"after-board-{width}.png", animations="disabled")
            if width < 600:
                cue.wait_for(state="visible")
                assert cue.bounding_box()["width"] >= 40
                cue.click()
                page.wait_for_function("document.querySelector('#dailyHubTabs').scrollLeft>0")
            assert page.evaluate("document.documentElement.scrollWidth-innerWidth") <= 1

            page.locator('[data-daily-hub-tab=value]').first.click()
            assert page.locator("#dailyHubEmpty").inner_text() == "Dnes bez VALUE tipu."
            if capture:
                page.screenshot(path=capture / f"after-empty-value-{width}.png", animations="disabled")
            page.evaluate("uxTest.state.morningOfferPreparing=true;uxTest.renderDailyHub()")
            assert page.locator("#dailyHubEmpty").inner_text() == "Pripravuje sa"
            page.evaluate("""() => {
                uxTest.state.morningOfferPreparing=false;
                uxTest.state.dailyHubTab='daily';
                uxTest.state.dashboardSearch='not-a-real-name';
                uxTest.renderDailyHub();
            }""")
            page.get_by_role("button", name="Zrušiť filter").click()
            assert page.locator('#dailyHubBody tr[data-hub-event]').count() == 1

            page.evaluate("""() => {
                const {state:s,renderRoute}=uxTest;
                s.feed.entitlements.result_categories=['top_daily','value'];
                s.resultsFilters={category:'all',tour:'',surface:'',window:'today',bettingDay:true};
                s.resultsPage=0;s.route='results';
                document.body.classList.remove('blinq-home');document.body.classList.add('blinq-route');
                document.querySelector('#predictionsView').hidden=true;
                document.querySelector('#routePanel').hidden=false;
                renderRoute('results');
            }""")
            history = page.get_by_role("button", name="Zobraziť históriu")
            if capture:
                history.scroll_into_view_if_needed()
                page.screenshot(path=capture / f"after-results-{width}.png", animations="disabled")
            history.click()
            assert page.locator("#resultsWindow").input_value() == "all"
            assert page.evaluate("uxTest.state.resultsFilters.bettingDay") is True
            context.close()
            browser.close()
            print(f"BlinQ member UX: continuation, empty states and history action pass at {width} px", flush=True)


if __name__ == "__main__":
    main()
