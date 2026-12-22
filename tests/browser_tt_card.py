"""Run with BLINQ_BROWSER set to the Chromium executable."""
import json
import os
from pathlib import Path
from browser_daily_hub_visible_count_2019 import SCENARIO, route_request, ORIGIN, browser_path, sync_playwright


def main():
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True,executable_path=browser_path())
        for width in (390,1440):
            page = browser.new_page(viewport=dict(width=width,height=950))
            page.route("**/*",route_request)
            page.on("pageerror",lambda e: print(str(e)))
            page.goto(ORIGIN+"/index.html?lang=sk",wait_until="networkidle")
            page.evaluate("""() => {document.querySelectorAll('dialog[open]').forEach(d=>d.close());
                document.querySelector('#bootSplash')?.remove();document.querySelector('#cookieConsent')?.remove();
                document.querySelector('#appShell').hidden=false;countTest.state.route='predictions';
                document.body.classList.add('blinq-home');}""")
            page.evaluate(SCENARIO,'elite')
            page.evaluate("""() => {BlinqAuth.ttBoard=async()=>({items:Array.from({length:5},(_,i)=>({
                players:['Adam Novák','Karol Malý'],side:i%2,start:new Date(Date.now()+3600000).toISOString(),
                observed:new Date().toISOString(),book:['Niké SK','Fortuna SK','Tipsport SK'][i%3],
                price:1.55+i/20,rank:i+1,probability:.68-i/100,...(i<3?{}:{added:true}),
                ...(i===4?{books:[{book:'Fortuna SK',price:1.70},{book:'Niké SK',price:1.80}]}:{})}))})}""")
            hub=page.locator('#dailyHub')
            folder=os.getenv('BLINQ_SHOTS')
            if folder and os.getenv('TT_BEFORE'):
                page.screenshot(path=f'{folder}/before-{width}.png')
                continue
            page.locator('[data-daily-hub-tab=value] + [data-daily-hub-tab=tt]').click(timeout=4000)
            page.wait_for_selector('[data-tt-rank="5"]',timeout=4000)
            assert page.locator('[data-tt-rank]').count()==5
            assert page.locator('[data-tt-rank] .hub-pick small').all_text_contents()==['TT']*5
            assert 'TEST' not in page.locator('#dailyHubBody').inner_text().upper()
            assert 'Niké' not in hub.inner_html()
            assert page.locator('[data-tt-rank] .is-added:visible').all_text_contents()==['DOPLNENÉ']*2
            assert [page.locator(f'[data-tt-rank="{r}"] .tt-book-dot').count() for r in (1,5)]==[1,2]
            assert '1.75' in page.locator('[data-tt-rank="5"]').inner_text()
            page.locator('[data-tt-detail="1"]').first.click(timeout=2000)
            assert 'Niké' not in page.locator('dialog[open]').inner_html()
            page.keyboard.press('Escape')
            assert page.url.endswith('#tt')
            assert page.evaluate('document.documentElement.scrollWidth<=innerWidth+1')
            if folder:
                page.screenshot(path=f'{folder}/after-{width}.png')
            page.locator('[data-daily-hub-tab=daily]').click()
            assert not page.locator('[data-tt-rank]').count()
            page.close()
            print('PASS',width)


if __name__=='__main__':
    main()
