"""Render both TT routes with synthetic rows; no live data or account access."""
import os
from pathlib import Path
from urllib.parse import urlparse

from browser_runtime_r43 import ORIGIN, WEB, browser_path, static_route, sync_playwright


LEAGUES = [
    ("  Czech Liga Pro  ", "Czech Liga Pro", "czech-liga-pro-v2.webp"),
    ("setka-cup", "Setka Cup", "setka-cup-v2.webp"),
    ("TT Cup", "TT Cup", "tt-cup-v2.webp"),
    ("tt-elite-series", "TT Elite Series", "tt-elite-series-v2.webp"),
    (None, "TT Elite Series", "tt-elite-series-v2.webp"),
    ("TT Cup Elite", "Stolný tenis", None),
    ("https://not-a-logo.example/image.svg", "Stolný tenis", None),
]
ASSETS = "/assets/tt-leagues/"
SETUP = """leagues => {
  document.documentElement.lang='sk';
  document.querySelectorAll('dialog[open]').forEach(d => d.close());
  document.querySelector('#bootSplash')?.remove();
  document.querySelector('#cookieConsent')?.remove();
  document.querySelector('#appShell').hidden=false;
  const s=ttLogosTest.state;
  s.feed={account:{is_admin:true,plan:'admin',status:'active'},results:[],
          entitlements:{plan:'admin',results:true,sections:{}}};
  const items=leagues.map((league,i)=>({
    ...(i===1?{competition:league}:league===null?{}:{league}),
    players:['Ukážkový hráč '+(i+1),'Syntetický súper '+(i+1)],
    side:0, rank:i+1, start:'2026-12-22T1'+i+':00:00Z',
    observed:'2026-12-22T09:00:00Z',book:'Niké SK',price:1.9,
    probability:.7,score:i%2?[1,3]:[3,1],added:i===0,
  }));
  BlinqAuth.ttBoard=async()=>({day:'2026-12-22',items});
  BlinqAuth.ttResults=async()=>({day:'2026-12-22',items,hours:720});
}"""


def route_request(route, before=False, broken=False):
    path = urlparse(route.request.url).path
    if path == "/app.js":
        source = (WEB / "app.js").read_text(encoding="utf-8")
        if before:
            import subprocess
            source = subprocess.check_output(
                ["git", "show", os.environ["TT_LOGOS_BEFORE_REF"] + ":web/app.js"],
                cwd=WEB.parent, text=True
            )
        original = "  boot();"
        assert source.count(original) == 1
        source = source.replace(original, "  window.ttLogosTest={state,setRoute};\n" + original)
        route.fulfill(content_type="application/javascript", body=source)
    elif broken and path == ASSETS + "czech-liga-pro-v2.webp":
        route.fulfill(status=404, content_type="text/plain", body="synthetic 404")
    else:
        static_route(route)


def verify_rows(page, cells, *, broken=False, results=False):
    assert cells.count() == len(LEAGUES), cells.count()
    for i, (_, name, filename) in enumerate(LEAGUES):
        cell = cells.nth(-1-i if results else i)
        assert cell.locator(".hub-tournament-copy b").inner_text() == name
        badge = cell.locator(".hub-tournament-logo")
        img = badge.locator("[data-tournament-logo]")
        if i == 0 and broken:
            badge.scroll_into_view_if_needed()
            cell.locator(".logo-failed .hub-logo-fallback").wait_for()
            assert badge.locator(".hub-logo-fallback").inner_text() == "LP"
            assert img.count() == 0
        elif filename:
            img.scroll_into_view_if_needed()
            img.evaluate("el => el.decode()")
            assert img.evaluate("el => getComputedStyle(el).padding") == "0px"
            frame, logo = badge.bounding_box(), img.bounding_box()
            for axis, size in (("x", "width"), ("y", "height")):
                gap = frame[size] - logo[size]
                assert 0 <= gap <= 2.1, (frame, logo)
                assert abs(logo[axis] - frame[axis] - gap / 2) <= 1, (frame, logo)
            assert img.get_attribute("src") == ASSETS + filename
            assert img.get_attribute("alt") == ""
            assert img.evaluate("el => el.complete && el.naturalWidth > 0 && el.naturalHeight > 0")
        else:
            assert img.count() == 0
            assert badge.inner_text() == "TT"
        if i in (1, 2, 5, 6):
            assert not cell.locator(".country-flag").count()
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth+1")


def main():
    before = bool(os.getenv("TT_LOGOS_BEFORE_REF"))
    shots = Path(os.environ["BLINQ_SHOTS"]) if os.getenv("BLINQ_SHOTS") else None
    if shots:
        shots.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True, executable_path=browser_path())
        for width in (390, 1440):
            for broken in ((False,) if before or width != 390 else (False, True)):
                context = browser.new_context(viewport={"width": width, "height": 940})
                context.route("**/*", lambda route: route_request(route, before, broken))
                page = context.new_page()
                errors, logo_urls = [], []
                page.on("pageerror", lambda e: errors.append(str(e)))
                page.on("request", lambda r: logo_urls.append(r.url) if ASSETS in r.url else None)
                page.goto(ORIGIN + "/?lang=sk", wait_until="networkidle")
                page.wait_for_function("window.ttLogosTest")
                page.evaluate(SETUP, [item[0] for item in LEAGUES])
                page.evaluate("ttLogosTest.setRoute('tt',false)")
                selectors = "#dailyHubBody [data-tt-rank] .hub-tournament"
                page.wait_for_selector(selectors)
                if not before:
                    verify_rows(page, page.locator(selectors), broken=broken)
                    assert page.locator(selectors).first.locator(".hub-mobile-started.is-added").count() == 1
                page.evaluate("ttLogosTest.setRoute('resultstt')")
                selectors = "#routePanel [data-tt-result] .hub-tournament"
                page.wait_for_selector(selectors)
                if before:
                    assert not page.locator(selectors + " img[data-tournament-logo]").count()
                else:
                    verify_rows(page, page.locator(selectors), broken=broken, results=True)
                    assert {urlparse(url).path for url in logo_urls} == {
                        ASSETS+f for _, _, f in LEAGUES if f
                    }, logo_urls
                    assert all(urlparse(url).netloc == "blinq.test" for url in logo_urls)
                if shots and not broken:
                    suffix = "before" if before else "after"
                    page.locator("#routePanel").screenshot(path=shots/f"{suffix}-{width}.png")
                assert not errors, errors
                print(f"PASS width={width} fixture={'before' if before else 'broken asset' if broken else 'four leagues'}")
                context.close()
        browser.close()


if __name__ == "__main__":
    main()
