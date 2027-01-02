"""Dots of the Slovak bookmakers next to the odds on the home offer. Fixtures only."""
import os
from browser_daily_hub_visible_count_2019 import SCENARIO, ORIGIN, browser_path, sync_playwright
from browser_tt_page import MOCK, route_request

INSIDE = """n=>{const r=document.createRange();r.selectNodeContents(n);const a=r.getBoundingClientRect(),b=n.closest('td').getBoundingClientRect();
  return a.left>=b.left-.5&&a.right<=b.right+.5&&a.height<40}"""

CLEAR = """n=>{const d=n.querySelector('.sk-marks').getBoundingClientRect(),l=n.parentElement.querySelector('small');
  if(!l||!l.getClientRects().length)return true;const r=document.createRange();r.selectNodeContents(l);const b=r.getBoundingClientRect();
  return d.bottom<=b.top+.5||d.left>=b.right||d.right<=b.left}"""


def main():
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True, executable_path=browser_path())
        for width in (320, 390, 768, 1000, 1440):
            page = browser.new_page(viewport=dict(width=width, height=950))
            page.route("**/*", route_request)
            page.goto(ORIGIN + "/index.html?lang=sk", wait_until="networkidle")
            page.evaluate(MOCK)
            page.evaluate(SCENARIO, 'elite')
            page.evaluate("""() => {
              const marks=[['n','t','f'],['t'],['n','f'],[]],feed=countTest.state.feed;let i=0;
              for(const key of Object.keys(feed))if(Array.isArray(feed[key])&&key.endsWith('_picks'))
                for(const row of feed[key])row.sk_books=marks[i++%4];
              countTest.renderDailyHub();
            }""")
            seen = page.evaluate("[...document.querySelectorAll('#dailyHubBody .hub-odds')].map(n=>n.querySelectorAll('.sk-marks i').length)")
            assert {0, 1, 2, 3} <= set(seen), (width, seen)
            for cell in page.locator('#dailyHubBody strong:has(.sk-marks):visible').all():
                assert cell.evaluate(INSIDE), (width, cell.inner_html())
                assert cell.evaluate(CLEAR), (width, 'dots cover the label', cell.evaluate('n=>n.parentElement.outerHTML'))
                assert cell.evaluate("n=>n.lastElementChild.classList.contains('sk-marks')")
            assert not any(name in page.locator('#dailyHubBody').inner_html() for name in ('Niké', 'Tipsport', 'Fortuna'))
            if os.getenv('BLINQ_SHOTS'):
                page.locator('#dailyHub').scroll_into_view_if_needed()
                page.locator('#dailyHub').screenshot(path=f"{os.environ['BLINQ_SHOTS']}/sk-{width}.png")
            page.close()
        browser.close()
    print('SK dots: colours, no names, inside the odds cell at 320-1440 px')


if __name__ == '__main__':
    main()
