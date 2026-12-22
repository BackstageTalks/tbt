"""Exercise the sport switch in the real Results route, without live credentials."""
from pathlib import Path
import os
from browser_member_results import route_request, ORIGIN, browser_path, sync_playwright


def main():
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True,executable_path=browser_path())
        for width in (390,1440):
            page = browser.new_page(viewport=dict(width=width,height=920))
            page.route("**/*",route_request)
            page.on("pageerror",lambda e: print(e))
            page.goto(ORIGIN,wait_until="networkidle")
            page.evaluate("""() => {
              document.querySelectorAll('dialog[open]').forEach(d=>d.close());
              document.querySelector('#bootSplash')?.remove();document.querySelector('#cookieConsent')?.remove();
              document.querySelector('#appShell').hidden=false;
              const s=memberTest.state;
              s.feed={account:{is_admin:true,plan:'admin',status:'active'},results:[],entitlements:{plan:'admin',results:true,sections:{}}};
              s.ui=s.ui||s.uiSource;
              s.resultsFilters={window:'all',category:'all'};
              memberTest.setRoute('results');
              BlinqAuth.ttResults=async()=>({day:'2026-12-22',items:[[3,1],[0,3],null,null].map((score,i)=>({
                players:['Adam Novák','Karol Malý'],side:0,start:(i===1?'2026-12-21':'2026-12-22')+'T10:00:00Z',
                book:'Niké SK',price:1.8,probability:.68,score,excluded:i===3}))})
            }""")
            shots=os.getenv('BLINQ_SHOTS')
            if os.getenv('TT_BEFORE'):
                page.screenshot(path=f'{shots}/before-{width}.png')
                continue
            initial=page.locator('#routePanel .metric-cards').inner_text(timeout=3000)
            page.locator('[data-sport-results=tt]').click(timeout=3000)
            page.wait_for_selector('#ttResults .metric-cards',timeout=3000)
            text=page.locator('#ttResults .metric-cards').inner_text()
            assert '50.00 %' in text and '-10.00 %' in text and '-0.20u' in text.lower(),text
            assert page.evaluate('document.documentElement.scrollWidth<=innerWidth+1')
            if shots:
                page.screenshot(path=f'{shots}/after-{width}.png')
            page.locator('#ttResults select').select_option('1')
            assert '80.00 %' in page.locator('#ttResults .metric-cards').inner_text()
            page.locator('[data-sport-results=tennis]').click()
            assert initial==page.locator('#routePanel .metric-cards').inner_text()
            page.close()
            print('PASS',width)


if __name__=='__main__':
    main()
