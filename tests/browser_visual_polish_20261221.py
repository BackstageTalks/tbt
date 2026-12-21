"""Offline Results readability, Telegram tier copy and qualification-only draw checks.

Use 320/390/900/1100/1363/1440 CSS px and synthetic records only. Optional
--before overlays files from the exact baseline solely for screenshots.
"""
from __future__ import annotations

import argparse
from copy import deepcopy
from pathlib import Path
from urllib.parse import urlparse

from playwright.sync_api import sync_playwright

from browser_runtime_r43 import ORIGIN, WEB, browser_path, static_route
from browser_bracket_finish import FIXTURE, SETUP

GROUPS = [
    dict(title="Komunita QA", description="komunitná skupina s FREE ", url="https://t.me/fixture_free", min_plan="rookie"),
    dict(title="Premium QA", description="prémiová skupina pre ELITE členov BlinQ komunity", url="https://t.me/fixture_elite", min_plan="elite"),
    dict(title="Vlastný text QA", description="Vlastný popis ELITE ligy (nemení sa)", url="https://t.me/fixture_custom", min_plan="elite"),
    dict(title="Iná úroveň QA", description="prémiová skupina pre ELITE členov BlinQ komunity", url="https://t.me/fixture_mismatch", min_plan="legend"),
]
FILTERS = """() => {
    const {state:s, renderResultsFilters, resultsSummary} = qaVisualPolish;
    s.route = 'results';
    s.feed = {...s.feed, account:{status:'active',plan:'elite'}, results:[]};
    s.resultsFilters = {category:'all',tour:'',surface:'',window:'today',dateFrom:'',dateTo:''};
    document.body.classList.remove('blinq-home','blinq-admin');
    document.body.classList.add('blinq-route');
    document.body.dataset.currentRoute = 'results';
    document.querySelectorAll('dialog[open]').forEach(n => n.close());
    document.getElementById('bootSplash')?.remove();
    document.getElementById('cookieConsent')?.remove();
    document.getElementById('appShell').hidden = false;
    document.getElementById('predictionsView').hidden = true;
    const host = document.getElementById('routePanel');
    host.hidden = false;
    host.innerHTML = '<div class="route-card route-card-clean">'+renderResultsFilters()+resultsSummary()+'</div>';
    host.querySelector('.results-filter-shell').classList.add('is-open');
}"""
TELEGRAM = """groups => {
    const {state:s,renderTelegramGroupsPanel} = qaVisualPolish;
    s.ui.telegram_groups = {enabled:true,groups:structuredClone(groups)};
    document.getElementById('predictionsView').hidden = false;
    renderTelegramGroupsPanel();
    return JSON.stringify(s.ui.telegram_groups.groups) === JSON.stringify(groups);
}"""
LOCALES = {
    "sk": "Bez dostupných kurzov", "cz": "Bez dostupných kurzů", "en": "No odds available",
    "de": "Keine Quoten verfügbar", "pl": "Brak dostępnych kursów", "hu": "Nincsenek elérhető oddsok",
}
GEOMETRY = """() => {
    const panel = document.querySelector('#routePanel');
    const card = panel.querySelector('.route-card');
    const labels = [...panel.querySelectorAll('.results-filter-field > span:first-child, .metric-card > :is(small,span)')];
    const rects = [...panel.querySelectorAll('.results-filter-field,.metric-card')]
        .map(n=>n.getBoundingClientRect()).filter(r=>r.width>0&&r.height>0);
    const collides = rects.some((a,i)=>rects.slice(i+1).some(b=>Math.min(a.right,b.right)-Math.max(a.left,b.left) > 2
        && Math.min(a.bottom,b.bottom)-Math.max(a.top,b.top) > 2));
    return {
        labelSizes: labels.filter(n=>n.getBoundingClientRect().width>0).map(n=>getComputedStyle(n).fontSize),
        colors: labels.filter(n=>n.getBoundingClientRect().width>0).map(n=>getComputedStyle(n).color),
        overflow: card.scrollWidth - card.clientWidth, collides
    };
}"""


def router(overlay):
    def route_request(route):
        parsed = urlparse(route.request.url)
        path = parsed.path.lstrip("/")
        if parsed.netloc != urlparse(ORIGIN).netloc:
            route.abort()
            return
        target = overlay / path if overlay else None
        file = target if target and target.is_file() else WEB / path
        if path == "app.js":
            source = file.read_text(encoding="utf-8")
            marker = "  boot();"
            assert source.count(marker) == 1
            route.fulfill(content_type="application/javascript", body=source.replace(
                marker, "  window.qaVisualPolish={state,renderResultsFilters,resultsSummary,renderTelegramGroupsPanel};\n" + marker))
        elif target and target.is_file():
            content_type = "text/css" if path.endswith(".css") else "application/javascript" if path.endswith(".js") else "text/html"
            route.fulfill(content_type=content_type, body=file.read_bytes())
        else:
            static_route(route)
    return route_request


def page_for(browser, width, locale, overlay):
    context = browser.new_context(viewport={"width": width, "height": 900}, device_scale_factor=1, reduced_motion="reduce")
    context.route("**/*", router(overlay))
    page = context.new_page()
    errors = []
    page.on("pageerror", lambda exc: errors.append(str(exc)))
    page.goto(f"{ORIGIN}/index.html?lang={locale}", wait_until="domcontentloaded")
    page.wait_for_function("window.qaVisualPolish && qaVisualPolish.state.ui")
    page.evaluate(FILTERS)
    return context, page, errors


def qualification_fixture():
    fixture = deepcopy(FIXTURE)
    tournament = fixture["tournaments"][0]
    fixture["tournaments"] = [tournament]
    tournament["name"] = "Turnaj QA – kvalifikácia"
    draw = tournament["draws"][0]
    tournament["draws"] = [draw]
    draw["partial"] = True
    draw["rounds"] = draw["rounds"][:1]
    draw["rounds"][0]["name"] = "Qualifications"
    if len(draw["rounds"][0]["matches"]) < 3:
        raise AssertionError("Need three synthetic matches to prove grid width")
    return fixture


def bracket(browser, width, overlay, shots, tag):
    context, page, errors = page_for(browser, width, "sk", overlay)
    try:
        # Use the same entry point as renderRoute('bracket'), with the
        # integration's synthetic auth, predictions and comparator.
        page.evaluate("""() => { document.body.dataset.currentRoute='bracket';
            const host = document.getElementById('routePanel');host.id='host'; }""")
        page.evaluate(SETUP, qualification_fixture())
        page.locator(".bracket-round h2").wait_for()
        assert page.locator(".bracket-partial").is_visible()
        if not overlay:
            assert page.locator(".bracket-round").count() == 1
            assert page.locator(".bracket-round-nav").count() == 0
            assert page.get_by_role("heading", name="Kvalifikácia").count() == 1
            assert page.locator(".bracket-link").count() == 0
            layout = page.locator(".bracket-round-matches").evaluate("""n=>{
                const boxes=[...n.children].map(c=>c.getBoundingClientRect());
                return {columns:new Set(boxes.map(r=>Math.round(r.left))).size,
                overflow:n.scrollWidth-n.clientWidth, visible:boxes.filter(r=>r.width>0&&r.height>0).length};
            }""")
            assert layout["columns"] in ({1} if width == 390 else {3, 4}), (width, layout)
            assert layout["overflow"] <= 1 and layout["visible"] >= 3, (width, layout)
        if shots:
            page.locator(".bracket-view").screenshot(path=shots / f"bracket-{width}-{tag}.png")
        if not overlay:
            # Switch to an ordinary synthetic knockout. Existing nav and
            # connector links must still use the full ordered rounds.
            page.evaluate(SETUP, deepcopy(FIXTURE))
            page.locator(".bracket-round-nav").wait_for()
            assert page.locator(".bracket-round").count() == len(FIXTURE["tournaments"][0]["draws"][0]["rounds"])
            assert page.locator(".bracket-link").count() > 0
        assert not errors, errors
    finally:
        context.close()


def checks(browser, width, locale, overlay, shots, tag):
    context, page, errors = page_for(browser, width, locale, overlay)
    try:
        if not overlay:
            assert page.locator(".metric-card").nth(2).locator("span").inner_text() == LOCALES[locale]
            assert page.locator(".metric-card").nth(2).locator("strong").inner_text() == "—"
            g = page.evaluate(GEOMETRY)
            assert g["labelSizes"] and set(g["labelSizes"]) == {"11px"}, (width, locale, g)
            assert set(g["colors"]) == {"rgb(174, 200, 188)"}, (width, locale, g)
            assert g["overflow"] <= 1 and not g["collides"], (width, locale, g)
        if shots:
            page.locator("#routePanel .route-card").screenshot(path=shots / f"results-{width}-{tag}.png")
        assert page.evaluate(TELEGRAM, GROUPS)
        host = page.locator("#telegramGroupsPanel")
        cards = host.locator(".tg-group-card")
        assert cards.count() == 4
        if not overlay and locale == "sk":
            descriptions = cards.locator(".tg-group-copy p").all_text_contents()
            assert descriptions == [
                "Komunitná skupina pre členov Bronze", "Prémiová skupina pre členov Gold",
                "Vlastný popis ELITE ligy (nemení sa)", "Prémiová skupina BlinQ"
            ], descriptions
            assert cards.nth(1).locator("a.tg-group-cta").get_attribute("href") == GROUPS[1]["url"]
            assert cards.nth(3).locator("button.tg-group-cta").get_attribute("data-upgrade-plan") == "legend"
        if shots:
            host.screenshot(path=shots / f"telegram-{width}-{tag}.png")
        assert not errors, errors
    finally:
        context.close()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path)
    parser.add_argument("--before", type=Path)
    args = parser.parse_args()
    if args.out:
        args.out.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True, executable_path=browser_path(), args=["--no-sandbox"])
        try:
            for width in (320,390,600,900,1100,1363,1440):
                checks(browser, width, "sk", None, args.out if width in (390,1440) else None, "after")
            for locale in LOCALES.keys() - {"sk"}:
                checks(browser, 390, locale, None, None, "after")
            for width in (390,1440):
                bracket(browser, width, None, args.out, "after")
                if args.before and args.out:
                    checks(browser, width, "sk", args.before, args.out, "before")
                    bracket(browser, width, args.before, args.out, "before")
        finally:
            browser.close()
    print("Visual polish: PASS (7 Results widths, 6 locales, exact Telegram copy and gates, qualification and knockout mobile/desktop)")


if __name__ == "__main__":
    main()
