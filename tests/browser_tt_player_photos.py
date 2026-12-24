"""TT offer and results: portraits, and missing_foto_m_tt/_w_tt when there is none or it fails."""
import os
from pathlib import Path
from urllib.parse import urlparse

from browser_runtime_r43 import ORIGIN, WEB, browser_path, sync_playwright
from browser_tt_league_logos import SETUP, route_request

PHOTOS = "/assets/player-photos/tt/"
NAMES = sorted(p.stem for p in (WEB/"assets/player-photos/tt").iterdir())
BROKEN = "adrian-panczyk"
# name, league, expected portrait, expected fallback
CASES = [("Zbigniew Nocun",None,"nocun-zbigniew","m"),("Miłosz Cesarz",None,"cesarz-milosz","m"),
         ("Adrian Panczyk",None,None,"m"),("Neznámy Hráč",None,None,"m"),("Anna Nowak",None,None,"w"),
         ("Jana Nováková",None,None,"w"),("Minda Michal",None,None,"m"),("Lukasz Francka",None,None,"m"),
         ("Zbigniew Nocun","tt-cup",None,"m"),("Jakub Nowak",None,None,"m")]


def routes(route):
    if urlparse(route.request.url).path==PHOTOS+BROKEN+".webp":
        route.fulfill(status=404,content_type="text/plain",body="synthetic 404")
    else:
        route_request(route)


def main():
    shots = os.getenv("BLINQ_SHOTS")
    names = [n.replace("-"," ") for n in NAMES if n!=BROKEN]
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True,executable_path=browser_path())
        for width in (390,1440):
            page = browser.new_context(viewport={"width":width,"height":940}).new_page()
            page.context.route("**/*",routes)
            errors = []
            page.on("pageerror",lambda e:errors.append(str(e)))
            page.goto(ORIGIN+"/?lang=sk",wait_until="networkidle")
            page.wait_for_function("window.ttLogosTest")
            page.evaluate(SETUP,[c[1] for c in CASES]+[None]*len(names))
            page.evaluate("""names=>{for(const f of ['ttBoard','ttResults']){const old=BlinqAuth[f];
              BlinqAuth[f]=async()=>{const d=await old();d.items.forEach((r,i)=>{r.players=[names[i],'Súper '+i];r.start='2026-12-22T12:'+String(i%60).padStart(2,'0')+':00Z';});return d;};}}""",
                          [c[0] for c in CASES]+names)
            for route,rows in (("tt","#dailyHubBody [data-tt-rank]"),("resultstt","#routePanel [data-tt-result]")):
                page.evaluate("r=>ttLogosTest.setRoute(r,false)",route)
                page.wait_for_selector(rows)
                seen = {}
                for row in page.locator(rows).all():
                    host = row.locator(".layered-player-avatar").first
                    host.scroll_into_view_if_needed()
                    name = row.locator("b[title]").first.get_attribute("title") if route=="tt" else row.locator(".results-match-player strong").inner_text()
                    page.wait_for_function("h=>[...h.querySelectorAll('img')].every(i=>i.hidden||i.complete)",arg=host.element_handle())
                    league = row.locator(".hub-tournament-copy b").inner_text()
                    seen[name,league] = host.evaluate("""h=>{const p=h.querySelector('[data-player-photo]'),f=h.querySelector('[data-player-fallback]');
                      return [p&&!p.hidden&&p.naturalWidth>0?p.getAttribute('src').split('/').pop().split('.')[0]:null,
                              f&&!f.hidden&&f.naturalWidth>0?f.getAttribute('src').match(/missing_foto_(.)_tt/)?.[1]??'tennis':null];}""")
                for name,league,photo,fallback in CASES:
                    got = seen.get((name,"TT Cup" if league else "TT Elite Series"))
                    if got is not None or route=="tt":
                        assert got==[photo,fallback],(route,name,league,got)
                shown = [n for n in names if seen.get((n,"TT Elite Series"),[None])[0]=="-".join(sorted(n.split()))]
                assert len(shown)==len(names) or route=="resultstt" and shown,(route,set(names)-set(shown))
                assert page.evaluate("document.documentElement.scrollWidth<=innerWidth+1")
                if shots:
                    page.evaluate("scrollTo(0,0)")
                    page.locator(rows).first.scroll_into_view_if_needed()
                    page.screenshot(path=str(Path(shots)/f"{route}-{width}.png"))
                print("PASS",width,route,len(seen),"rows",len(shown),"portraits")
            assert not errors,errors
        browser.close()


if __name__=="__main__":
    main()
