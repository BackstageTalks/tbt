"""Real UI entry points, synthetic fixtures only. Screenshots for both sports."""
import os
from pathlib import Path
from browser_tt_page import MOCK, ORIGIN, SCENARIO, route_request, sync_playwright
from browser_runtime_r43 import browser_path

DATA = """() => {
 const day=countTest.bratislavaBettingDayKey(Date.now(),6),base=Date.parse(day+'T10:00:00Z');
 const tt=(i,o={})=>({players:['Model A '+i,'Model B '+i],side:0,rank:i+1,start:new Date(base+i*600000).toISOString(),
   observed:new Date(base+i*600000-3600000).toISOString(),book:'Niké SK',price:1.8,probability:.73,score:[3,1],...o});
 const lock=(i,o={})=>{const {book,price,...p}=tt(i,o); return {...p,books:[{book:'Niké SK',price:1.4}],
  yield_quote:{book:'Niké SK',price:1.4,observed:new Date(Date.parse(p.observed)-60000).toISOString()},...o};};
 const top=[tt(0)],winners=[lock(0),lock(1),lock(2,{yield_quote:null,score:[1,3]}),lock(3,{score:[1,3]}),lock(4,{score:null})];
 BlinqAuth.ttBoard=async()=>({day,items:top,winners});
 BlinqAuth.ttResults=async()=>({day,hours:null,items:top,winners});
 const hb=(i,o={})=>({league:'de-hbl',players:['Test Home '+i,'Test Away '+i],side:0,rank:i+1,start:new Date(base+i*600000).toISOString(),observed:new Date(base+i*600000-3600000).toISOString(),price:1.5,probability:.7,score:[30,25],...o});
 const daily=[hb(0),hb(1,{score:[25,30]})],goals=[hb(0,{side:1,line:57.5,price:1.8})];
 BlinqAuth.handballBoard=async()=>({day,total:2,cards:{daily:{items:daily,locked:0},goals:{items:goals,locked:0}}});
 BlinqAuth.handballResults=async()=>({day,hours:null,cards:{daily,goals}});
}"""

def main():
    directory = Path(os.getenv("BLINQ_SHOTS", "/tmp/blinq-sport-yield-shots"))
    directory.mkdir(parents=True,exist_ok=True)
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True, executable_path=os.getenv("BLINQ_BROWSER") or browser_path(),args=["--no-sandbox"])
        for width in (390,1440):
            page=browser.new_page(viewport={"width":width,"height":920})
            page.route("**/*",route_request)
            errors=[];page.on("pageerror",lambda exc:errors.append(str(exc)))
            page.goto(ORIGIN+"/index.html?lang=sk",wait_until="networkidle")
            page.wait_for_function("window.countTest && countTest.state.ui?.elements?.SIDEBAR_RESULTS?.access")
            page.evaluate(MOCK);page.evaluate(SCENARIO,"elite")
            page.evaluate("countTest.state.ui.elements.SIDEBAR_RESULTS.access.elite='active'")
            page.evaluate(DATA)
            page.evaluate("countTest.state.ui.dashboard.tt_hub={};countTest.state.ui.dashboard.handball_hub={enabled:true}")
            page.evaluate("countTest.setRoute('resultstt')")
            page.wait_for_selector("[data-tt-result]")
            def select(sport,category):
                if page.locator("[data-tt-filter-toggle]").is_visible() and not page.locator("#"+sport+"Category").is_visible():
                    page.locator("[data-tt-filter-toggle]").click()
                page.locator("#"+sport+"Category").select_option(category)
            select("tt","winner")
            before=page.locator("#routePanel").inner_text()
            assert "YIELD" not in before and "Overený kurz" not in before
            page.screenshot(path=str(directory/f"tt-before-{width}.png"))
            page.evaluate("countTest.state.ui.dashboard.tt_hub.verified_yield=true;countTest.setRoute('resultstt')")
            page.wait_for_function("document.querySelector('#routePanel').innerText.includes('Overený kurz')")
            text=page.locator("#routePanel").inner_text()
            assert "Overený kurz: 3/4" in text and "YIELD" in text and "-0.20u" in text, text
            values=page.locator("[data-tt-result] .result-units").all_inner_texts(); print("TT unit cells",values,flush=True); assert [v.strip() for v in values].count("—")==1,values
            page.screenshot(path=str(directory/f"tt-after-{width}.png"))
            select("tt","all")
            assert "Overený kurz: 3/4" in page.locator("#routePanel").inner_text()
            assert "+0.20u" in page.locator("#routePanel").inner_text()
            page.evaluate("countTest.setRoute('resultshandball')")
            page.wait_for_selector("[data-hb-result]")
            before=page.locator("#routePanel").inner_text()
            assert "Overený kurz" not in before
            page.screenshot(path=str(directory/f"hb-before-{width}.png"))
            page.evaluate("countTest.state.ui.dashboard.handball_hub.verified_yield=true;countTest.setRoute('resultshandball')")
            page.wait_for_function("document.querySelector('#routePanel').innerText.includes('Overený kurz')")
            text=page.locator("#routePanel").inner_text()
            assert "Overený kurz: 3/3" in text and "YIELD" in text and "+0.30u" in text,text
            page.screenshot(path=str(directory/f"hb-after-{width}.png"))
            assert page.evaluate('document.documentElement.scrollWidth <= innerWidth+1'),width
            assert not errors,errors
            print(f"{width}: TT/HB before+after, dedup and stake denominators PASS")
            page.close()
        browser.close()

if __name__=="__main__":
    main()
