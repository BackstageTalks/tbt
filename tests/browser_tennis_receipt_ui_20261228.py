"""Synthetic browser gate for the opt-in tennis results receipts UI."""
import os
from pathlib import Path
from urllib.parse import urlparse
from playwright.sync_api import sync_playwright
from browser_runtime_r43 import ORIGIN, WEB, browser_path, static_route

def route_request(route):
    if urlparse(route.request.url).path != "/app.js":
        return static_route(route)
    source=(WEB/"app.js").read_text()
    assert source.count("  boot();")==1
    route.fulfill(content_type="application/javascript",body=source.replace("  boot();",
        "  window.d1Harness={state,renderResultsFilters,renderResults,settledPublishedEntries,resultsSummary};\n  boot();"))

def main():
    out=Path(os.getenv("BLINQ_SCREENSHOTS","/tmp/blinq-track-D/d1-evidence"));out.mkdir(parents=True,exist_ok=True)
    with sync_playwright() as pw:
        browser=pw.chromium.launch(headless=True,executable_path=browser_path())
        for width in (360,390,1280):
            ctx=browser.new_context(viewport={"width":width,"height":920});ctx.route("**/*",route_request)
            page=ctx.new_page();page.goto(ORIGIN+"/index.html?lang=sk",wait_until="networkidle")
            page.wait_for_function("window.d1Harness && d1Harness.state.ui")
            page.evaluate("""() => {
              const t=d1Harness,s=t.state;document.querySelector('#authDialog')?.close();document.querySelector('#bootSplash')?.remove();document.querySelector('#cookieConsent')?.remove();
              document.querySelector('#appShell').hidden=false;
              const host=document.querySelector('#routePanel');host.hidden=false;host.className='route-card-clean';
              document.body.classList.remove('blinq-admin');document.body.classList.add('blinq-route');
              s.route='results';s.resultsFilters={category:'all',window:'all',tour:'',surface:''};
              const p={section:'top_daily',market:'match_winner',selection_id:'p1',selection:'Synthetic Alpha',odds:2.1,issued_at:'2026-12-27T09:00:00Z',model_probability:.72,result:{status:'win',correct:true,profit_units:1.1}};
              const row=(id,data)=>({event_id:id,scheduled_at:'2026-12-27T15:00:00Z',player1:{id:'p1',name:'Synthetic Alpha'},player2:{id:'p2',name:'Synthetic Beta'},tour:'ATP',tournament:'Synthetic fixture',surface:'hard',market_publications:[{...p,...data}]});
              s.feed={...s.feed,entitlements:{result_categories:['top_daily'],results_history_hours:null},results:[row('a',{added:true,tennis_receipt:{strict_true_clv:true,closing_odds:2,clv_pct:5,movement_pp:3,movement_at:'2026-12-27T13:00:00Z'}}),row('b',{added:false}),row('c',{})]};
              window.d1Draw=()=>{host.innerHTML=t.renderResultsFilters()+t.resultsSummary()+t.renderResults();host.querySelector('.results-filter-shell').classList.add('is-open');};
              s.ui.presentation_flags={};d1Draw();
            }""")
            host=page.locator("#routePanel")
            assert host.locator(".results-card-row").count()==3
            assert host.locator("#tennisResultsOffer").count()==0
            host.screenshot(path=str(out/f"d1-{width}-before.png"))
            page.evaluate("d1Harness.state.ui.presentation_flags.tennis_receipt_ui_v1=true;d1Draw()")
            assert host.locator("#tennisResultsOffer").count()==1
            assert host.locator(".tennis-receipt-tag").count()==3
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth+1")
            host.screenshot(path=str(out/f"d1-{width}-after.png"))
            for scope in ("morning","added"):
                page.evaluate("(scope)=>{d1Harness.state.resultsFilters.offer=scope;d1Draw()}",scope)
                assert host.locator(".results-card-row").count()==1
                assert host.locator("#tennisResultsOffer").input_value()==scope
            print(f"PASS results filter/labels/unknown history at {width}px")
            ctx.close()
        browser.close()
if __name__=="__main__":main()
