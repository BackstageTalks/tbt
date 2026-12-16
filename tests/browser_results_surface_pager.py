"""Results localization and paging through the UI, with synthetic results only."""
import os
from pathlib import Path
from urllib.parse import urlparse

from playwright.sync_api import expect, sync_playwright

from browser_runtime_r43 import ORIGIN, WEB, browser_path, static_route


def route_request(route):
    if urlparse(route.request.url).path != "/app.js":
        return static_route(route)
    app_source = Path(os.environ["BLINQ_RESULTS_BASELINE"]) if os.getenv("BLINQ_RESULTS_BASELINE") else WEB / "app.js"
    source = app_source.read_text(encoding="utf-8")
    marker = "  boot();"
    assert source.count(marker) == 1
    route.fulfill(
        content_type="application/javascript",
        body=source.replace(marker, "  window.resultsSurfaceQA={state,renderRoute};\n" + marker),
    )


def main():
    screenshots = os.getenv("BLINQ_RESULTS_SCREENSHOTS")
    before = bool(os.getenv("BLINQ_RESULTS_BASELINE"))
    if screenshots:
        Path(screenshots).mkdir(parents=True, exist_ok=True)
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True, executable_path=os.getenv("BLINQ_BROWSER") or (None if os.getenv("PLAYWRIGHT_BROWSERS_PATH") else browser_path()))
        for lang, width in [("sk", 390), ("sk", 1440), ("en", 1440), ("cz", 1440)]:
            page = browser.new_page(viewport={"width": width, "height": 900}, timezone_id="Europe/Bratislava")
            page.set_default_timeout(10000)
            page.clock.set_fixed_time(1797357600000)
            errors = []
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.route("**/*", route_request)
            page.goto(f"{ORIGIN}/index.html?lang={lang}", wait_until="networkidle")
            page.wait_for_function("window.resultsSurfaceQA?.state.ui")
            page.evaluate("""() => {
                const {state:s,renderRoute}=resultsSurfaceQA;
                const when=new Date(Date.now()-3600000).toISOString();
                s.feed.account={is_admin:true,role:'admin',plan:'admin',status:'active'};
                s.feed.results=Array.from({length:54},(_,i)=>({
                    event_id:'results-pager-'+i,tour:'WTA',
                    surface:i<51?'clay':['hard','indoor_hard','grass'][i-51],
                    scheduled_at:when,tournament:'QA Synthetic Open',
                    player1:{id:'qa-a-'+i,name:'Fixture Alpha '+i},
                    player2:{id:'qa-b-'+i,name:'Fixture Beta '+i},
                    market_publications:[{
                        section:'top_daily',market:'match_winner',selection:'Fixture Alpha '+i,
                        selection_id:'qa-a-'+i,issued_at:when,price_status:'priced',odds:1.6,
                        result:{status:'hit',correct:true,staked_units:1,profit_units:0.6}
                    }]
                }));
                s.resultsFilters={category:'all',tour:'',surface:'',window:'all',
                    dateFrom:'',dateTo:'',bettingDay:true};
                s.resultsPage=0;
                document.querySelectorAll('dialog[open]').forEach(x=>x.close());
                for(const id of ['bootSplash','cookieConsent','authDialog'])document.getElementById(id)?.remove();
                document.querySelector('#appShell').hidden=false;
                document.querySelector('#routePanel').hidden=false;
                document.querySelector('#predictionsView').hidden=true;
                document.body.classList.remove('blinq-home');
                document.body.classList.add('blinq-route');
                s.route='results';
                renderRoute('results');
            }""")
            toggle = page.locator("[data-results-filter-toggle]")
            surface = page.locator("#resultsSurface")
            if width == 390:
                toggle.click()
            assert surface.locator("option").evaluate_all("(opts)=>opts.map(o=>o.value)") == [
                "", "clay", "grass", "hard"
            ]
            if not before:
                labels = {
                    "sk": ["Antuka", "Tráva", "Tvrdý povrch"],
                    "en": ["Clay", "Grass", "Hard"],
                    "cz": ["Antuka", "Tráva", "Tvrdý povrch"],
                }[lang]
                expect(surface.locator("option:not([value=''])")).to_have_text(labels)
            surface.select_option("clay")
            expect(surface).to_have_value("clay")
            # A Results rerender closes the mobile filter; reopen to show the selected label.
            if width == 390 and not surface.is_visible():
                toggle.click()
            if screenshots and lang == "sk":
                surface.scroll_into_view_if_needed()
                page.screenshot(path=str(Path(screenshots) / f"{'before' if before else 'after'}-{width}.png"))
            rows = page.locator(".results-table tbody tr")
            expect(rows).to_have_count(50)
            next_button, prev_button = page.locator("#resultsNextPage"), page.locator("#resultsPrevPage")
            if not before:
                prev_label, next_label = {
                    "sk": ("Predchádzajúca strana", "Ďalšia strana"),
                    "en": ("Previous page", "Next page"),
                    "cz": ("Předchozí strana", "Další strana"),
                }[lang]
                expect(prev_button).to_have_accessible_name(prev_label)
                expect(next_button).to_have_accessible_name(next_label)
            expect(prev_button).to_be_disabled()
            expect(next_button).not_to_be_focused()
            for _ in range(100):
                page.keyboard.press("Tab")
                if next_button.evaluate("(button) => button === document.activeElement"):
                    break
            expect(next_button).to_be_focused()
            first_row = rows.first.inner_text()
            page.keyboard.press("Enter")
            expect(rows).to_have_count(1)
            expect(next_button).to_be_disabled()
            if before:
                prev_button.press("Space")
            else:
                expect(prev_button).to_be_focused()
                page.keyboard.press("Space")
                expect(next_button).to_be_focused()
            expect(surface).to_have_value("clay")
            expect(rows.first).to_have_text(first_row, use_inner_text=True)
            next_button.click()
            expect(rows).to_have_count(1)
            prev_button.click()
            expect(rows).to_have_count(50)
            if width == 390 and not surface.is_visible():
                toggle.click()
            surface.select_option("hard")
            expect(rows).to_have_count(2)
            expect(rows.locator(".result-odds")).to_have_text(["1.60", "1.60"])
            expect(next_button).not_to_be_focused()
            expect(prev_button).not_to_be_focused()
            if not before:
                # Extend only this final scenario to exercise the interior of a three-page list.
                page.evaluate("""() => {
                    const {state, renderRoute} = resultsSurfaceQA;
                    const original = state.feed.results;
                    state.feed.results = original.concat(original.map((row, i) => ({
                        ...row, event_id: 'extra-' + i
                    })));
                    state.resultsFilters.surface = '';
                    renderRoute('results');
                }""")
                next_button.click()
                expect(rows).to_have_count(50)
                expect(next_button).to_be_focused()
                page.keyboard.press("Enter")
                expect(rows).to_have_count(8)
                expect(prev_button).to_be_focused()
                page.keyboard.press("Space")
                expect(rows).to_have_count(50)
                expect(prev_button).to_be_focused()
            assert not errors, (lang, width, errors)
            print(f"{lang}/{width}: clay 50→1→50; hard (incl. indoor) 2; JS errors 0")
            page.close()
        browser.close()


if __name__ == "__main__":
    main()
