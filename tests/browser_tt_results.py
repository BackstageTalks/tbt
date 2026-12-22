"""Exercise the sport switch in the real Results route, without live credentials."""
from pathlib import Path
import os
from browser_member_results import route_request, ORIGIN, browser_path, sync_playwright


def main():
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True,executable_path=browser_path())
        for width in (320,390,600,768,901,1100,1440):
            page = browser.new_page(viewport=dict(width=width,height=920))
            page.route("**/*",route_request)
            errors=[]
            page.on("pageerror",lambda e: errors.append(str(e)))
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
              BlinqAuth.ttResults=async()=>({day:'2026-12-22',items:[[3,1],[3,0],null,null].map((score,i)=>({
                players:['Adam Novák','Mikuláš Alexander Dlhé Priezvisko'],side:i===1?1:0,start:(i===1?'2026-12-21':'2026-12-22')+'T10:00:00Z',
                book:'Niké SK',books:i===0?[{book:'Niké SK',price:1.7},{book:'Tipsport SK',price:1.8},{book:'Fortuna SK',price:1.9}]:undefined,price:1.8,probability:.68,score,excluded:i===3}))})
            }""")
            shots=os.getenv('BLINQ_SHOTS')
            initial=page.locator('#routePanel .metric-cards').inner_text(timeout=3000)
            page.locator('[data-sport-results=tt]').click(timeout=3000)
            page.wait_for_selector('#ttResults .metric-cards',timeout=3000)
            if os.getenv('TT_BEFORE'):
                if width in (390,1440):
                    page.locator('#routePanel').screenshot(path=f'{shots}/before-{width}.png')
                page.close()
                continue
            text=page.locator('#ttResults .metric-cards').inner_text()
            assert '50.00 %' in text and '-10.00 %' in text and '-0.20u' in text.lower(),text
            assert page.evaluate('document.documentElement.scrollWidth<=innerWidth+1')
            rows=page.locator('#ttResults .results-card-row')
            assert rows.count()==4
            assert rows.nth(1).locator('.result-prediction').inner_text()=='Mikuláš Alexander Dlhé Priezvisko'
            assert rows.nth(1).locator('.result-status').inner_text().endswith('3 : 0')
            assert rows.nth(2).locator('.result-units').inner_text()=='—'
            assert rows.nth(3).locator('.result-status').inner_text().endswith('Vyradené')
            assert rows.first.locator('.results-opponent').evaluate('(el) => el.getBoundingClientRect().width > 100')
            assert rows.first.locator('.result-odds').get_attribute('data-label')=='Kurz'
            assert rows.first.locator('.tt-book-dot').count()==3
            assert rows.first.locator('.tt-results-quote').evaluate('(el) => el.getBoundingClientRect().right <= el.parentElement.getBoundingClientRect().right+1')
            if shots and width in (390,1440):
                page.locator('#routePanel').screenshot(path=f'{shots}/after-{width}.png')
            period=page.locator('#ttResults select')
            period.focus()
            period.select_option('1')
            assert period.evaluate('(el) => el===document.activeElement')
            assert page.locator('#ttResults .result-prediction').first.get_attribute('data-label')=='Predikcia'
            assert '80.00 %' in page.locator('#ttResults .metric-cards').inner_text()
            page.locator('[data-sport-results=tennis]').click()
            assert initial==page.locator('#routePanel .metric-cards').inner_text()
            if width==390:
                for data in ("{items:[],hours:6}", "{day:'2026-12-22',items:[],hours:168}"):
                    page.evaluate(f"BlinqAuth.ttResults=async()=>({data})")
                    page.locator('[data-sport-results=tt]').click()
                    page.locator('#ttResults .ux-empty-results').wait_for()
                    assert page.locator('#ttResults select option[value="1"]').count()==1
                    assert page.locator('#ttResults select option[value="30"]').count()==0
                    page.locator('[data-sport-results=tennis]').click()
                page.evaluate("() => { BlinqAuth.ttResults=async()=>{throw Error('offline')}; }")
                page.locator('[data-sport-results=tt]').click()
                page.locator('#ttResults [role=alert]').wait_for()
                page.evaluate("BlinqAuth.ttResults=async()=>({items:[],hours:6})")
                page.locator('#ttResults button').click()
                page.locator('#ttResults .ux-empty-results').wait_for()
            assert not errors,errors
            page.close()
            print('PASS',width)


if __name__=='__main__':
    main()
