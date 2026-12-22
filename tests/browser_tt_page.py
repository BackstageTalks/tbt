"""The table tennis page: offer, results, KPIs and the small detail bubble. Fixtures only."""
import os
from browser_daily_hub_visible_count_2019 import SCENARIO, route_request, ORIGIN, browser_path, sync_playwright

MOCK = """() => {document.querySelectorAll('dialog[open]').forEach(d=>d.close());
  document.querySelector('#bootSplash')?.remove();document.querySelector('#cookieConsent')?.remove();
  document.querySelector('#appShell').hidden=false;countTest.state.route='predictions';document.body.classList.add('blinq-home');}"""
DATA = """() => {
  const day=new Date(Date.now()+3600000).toISOString().slice(0,10);
  const row=(i,o={})=>({players:['Adam Novák '+i,'Karol Malý'],side:i%2,rank:i+1,start:new Date(Date.now()+(i+1)*600000).toISOString(),
    observed:new Date(Date.now()-600000).toISOString(),book:'Niké SK',price:1.8,probability:.68,score:null,...o});
  const today=[row(0,{score:[3,1]}),row(1,{score:[3,0]}),row(2),row(3,{added:true}),
    row(4,{added:true,book:'Fortuna SK',price:1.75,books:[{book:'Fortuna SK',price:1.7},{book:'Niké SK',price:1.8}]})];
  const old=Array.from({length:60},(_,i)=>row(i,{players:['Starý '+i,'Súper'],side:0,score:i%2?[3,2]:[1,3],start:new Date(Date.now()-(3+i%20)*86400000).toISOString()}));
  BlinqAuth.ttBoard=async()=>({day,items:today});
  BlinqAuth.ttResults=async()=>({day,hours:null,items:[...today,...old,row(9,{players:['Zrušený','X'],excluded:true})]});}"""


def main():
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True, executable_path=browser_path())
        folder = os.getenv('BLINQ_SHOTS')
        for width in (320, 390, 768, 1440):
            page = browser.new_page(viewport=dict(width=width, height=950))
            page.route("**/*", route_request)
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.goto(ORIGIN + "/index.html?lang=sk", wait_until="networkidle")
            page.evaluate(MOCK)
            page.evaluate(SCENARIO, 'elite')
            page.evaluate(DATA)
            kpis = page.locator('#dashboardKpis').inner_text()
            # The home table keeps its TT tab with the offer only; tennis tabs and KPIs stay.
            tab = page.locator('[data-daily-hub-tab=value] + [data-daily-hub-tab=tt]')
            tab.evaluate('n=>n.click()')
            page.wait_for_selector('[data-tt-rank="5"]')
            names = "[...document.querySelectorAll('#dailyHubTabs [data-daily-hub-tab]')].map(n=>n.dataset.dailyHubTab)"
            tabs = page.evaluate(names)
            assert len(tabs) > 5 and not page.url.endswith('#tt')
            assert page.locator('#dashboardKpis').inner_text() == kpis and not page.locator('[data-tt-view]').count()
            if folder:
                page.screenshot(path=f'{folder}/tt-home-{width}.png')
            page.locator('[data-daily-hub-tab=daily]').evaluate('n=>n.click()')
            assert not page.locator('[data-tt-rank]').count()
            page.evaluate("document.querySelector('#ttNavLink').click()")
            page.wait_for_selector('[data-tt-rank="5"]')
            assert page.url.endswith('#tt') and page.title() == 'Stolný tenis · BlinQ'
            assert page.locator('#dashboardHero').is_visible() and page.locator('#dashboardKpis').is_visible()
            assert page.locator('#dailyHub h2').inner_text().strip().lower() == 'stolný tenis'
            assert page.locator('#dailyHubTabs [role=tab]').count() == 2
            assert page.locator('[data-tt-rank]').count() == 5
            # Scores read from the predicted player's side: 3:1 won, 0:3 lost.
            assert page.locator('.tt-detail.is-win').inner_text().split() == ['VÝHRA', '3', ':', '1']
            assert page.locator('.tt-detail.is-loss').inner_text().split() == ['PREHRA', '0', ':', '3']
            assert page.locator('[data-tt-rank] .is-added:visible').all_text_contents() == ['DOPLNENÉ'] * 2
            assert page.locator('[data-tt-rank="5"] .tt-book-dot').count() == 2
            assert [page.locator(f'[data-tt-rank="{r}"] .tt-units').inner_text().lower() for r in (1, 2)] == ['+0.80u', '-1.00u']
            for cell in page.locator('.tt-detail').all():
                assert cell.evaluate("n=>{const a=n.getBoundingClientRect(),b=n.closest('td').getBoundingClientRect(),t=n.querySelector('.tt-outcome').getBoundingClientRect();return a.right<=b.right+1&&t.width<=a.width+1&&t.right<=a.right+1&&n.scrollWidth<=n.clientWidth+1}"), width
            kpi = page.locator('#dashboardKpis').inner_text()
            assert '50.0%' in kpi and '-10.0%' in kpi, kpi
            for rank in (1, 5):
                button = page.locator(f'[data-tt-rank="{rank}"] [data-tt-detail]')
                button.scroll_into_view_if_needed()
                button.click()
                bubble = page.locator('#ttPopover')
                b, a = bubble.bounding_box(), button.bounding_box()
                assert b['x'] >= 0 and b['x'] + b['width'] <= width and b['height'] < 330
                gap = b['y'] - (a['y'] + a['height']) if b['y'] > a['y'] else a['y'] - (b['y'] + b['height'])
                assert 0 <= gap <= 12, (width, rank, a, b)
                if folder and rank == 5:
                    page.screenshot(path=f'{folder}/tt-offer-{width}.png')
            text = bubble.inner_text()
            assert '1.80' in text and '1.70' in text and '1.75' in text and 'Niké' not in bubble.inner_html()
            page.keyboard.press('Escape')
            assert not bubble.count()
            page.locator('[data-tt-view=results]').click()
            assert page.locator('[data-tt-rank]').count() == 50
            page.locator('[data-tt-more]').click()
            assert page.locator('[data-tt-rank]').count() == 63
            assert page.locator('.tt-detail.is-pending').count() == 0 and page.locator('.tt-detail.is-void').count() == 1
            if folder:
                page.evaluate('scrollTo(0,0)')
                page.screenshot(path=f'{folder}/tt-results-{width}.png')
            box = page.locator('[data-tt-period]').bounding_box()
            assert box['x'] + box['width'] <= width - 8 and box['width'] >= 55, (width, box)
            page.locator('[data-tt-period]').select_option('1')
            assert page.locator('[data-tt-rank]').count() == 3
            assert page.evaluate('document.documentElement.scrollWidth<=innerWidth+1')
            # Losing results access removes the cached history and its KPIs.
            page.evaluate("""()=>{const deny=async()=>{const e=new Error('x');e.status=403;throw e;};window.keep=BlinqAuth.ttResults;BlinqAuth.ttResults=deny;
              const now=Date.now;Date.now=()=>now()+61000;document.querySelector('[data-tt-view=results]').click();}""")
            page.wait_for_function("!document.querySelector('[data-tt-rank]')&&/členstva/.test(document.querySelector('#dailyHubEmpty').textContent)")
            assert '%' not in page.locator('#dashboardKpis').inner_text()
            page.evaluate("BlinqAuth.ttResults=window.keep;document.querySelector('[data-tt-view=offer]').click()")
            page.evaluate("document.querySelector('.reference-navigation [data-route=predictions]').click()")
            assert page.locator('#dashboardHero').is_visible() and not page.locator('[data-tt-rank]').count()
            assert page.evaluate(names) == tabs
            assert '-10.0%' not in page.locator('#dashboardKpis').inner_text()
            page.go_back()
            page.wait_for_selector('[data-tt-rank]')
            page.evaluate("document.querySelector('.reference-navigation [data-route=results]').click()")
            assert not page.locator('[data-sport-results]').count()
            assert not errors, errors
            page.close()
            print('PASS', width)


if __name__ == '__main__':
    main()
