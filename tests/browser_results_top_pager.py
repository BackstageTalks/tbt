"""Results: the pager above the list and the one below share one page; every control fits a finger. Synthetic data only."""
from urllib.parse import urlparse

from playwright.sync_api import expect, sync_playwright
from browser_runtime_r43 import ORIGIN, WEB, browser_path, static_route
from browser_ui_audit_wave1 import shot

PREPARE = """()=>{const {state:s,renderRoute}=resultsTest,when=new Date(Date.now()-3600000).toISOString();
  s.feed.account={is_admin:true,role:'admin',plan:'admin',status:'active'};
  s.feed.results=Array.from({length:123},(_,i)=>({event_id:'top-pager-'+i,tour:'WTA',surface:'clay',scheduled_at:when,tournament:'QA Synthetic Open',
    player1:{id:'a'+i,name:'Fixture Alpha '+i},player2:{id:'b'+i,name:'Fixture Beta '+i},
    market_publications:[{section:'top_daily',market:'match_winner',selection:'Fixture Alpha '+i,selection_id:'a'+i,issued_at:when,price_status:'priced',odds:1.6,
      result:{status:'hit',correct:true,staked_units:1,profit_units:0.6}}]}));
  s.resultsFilters={category:'all',tour:'',surface:'',window:'all',dateFrom:'',dateTo:'',bettingDay:true};s.resultsPage=0;
  document.querySelectorAll('dialog[open]').forEach(x=>x.close());for(const id of ['bootSplash','cookieConsent'])document.getElementById(id)?.remove();
  document.querySelector('#appShell').hidden=false;document.querySelector('#routePanel').hidden=false;document.querySelector('#predictionsView').hidden=true;
  document.body.classList.remove('blinq-home');document.body.classList.add('blinq-route');s.route='results';renderRoute('results');}"""
PAGES = "()=>[...document.querySelectorAll('#routePanel .results-pagination-nav span strong')].map(n=>n.textContent)"


def route_request(route):
    if urlparse(route.request.url).path == '/app.js':
        source = (WEB / 'app.js').read_text(encoding='utf-8')
        assert source.count('  boot();') == 1
        route.fulfill(content_type='application/javascript', body=source.replace(
            '  boot();', '  window.resultsTest={state,renderRoute,topResultsPager};\n  boot();'))
    else:
        static_route(route)


def check(browser, width):
    touch = width < 900
    context = browser.new_context(viewport={'width': width, 'height': 844}, has_touch=touch, is_mobile=touch, service_workers='block')
    context.route('**/*', route_request)
    page, errors = context.new_page(), []
    page.on('pageerror', lambda e: errors.append(str(e)))
    page.goto(ORIGIN + '/?lang=sk', wait_until='networkidle')
    page.wait_for_function('window.resultsTest&&resultsTest.state.ui')
    page.evaluate(PREPARE)
    upper, rows = page.locator('.results-pagination-top'), page.locator('.results-table tbody tr')
    expect(rows).to_have_count(50)
    expect(upper).to_be_visible()
    assert upper.bounding_box()['y'] < rows.first.bounding_box()['y'], width
    before, after = upper.locator('[data-results-step="-1"]'), upper.locator('[data-results-step="1"]')
    expect(before).to_be_disabled()
    after.click()                                       # upper forward: both show page 2
    assert page.evaluate(PAGES) == ['2', '2'], width
    page.locator('#resultsNextPage').click()            # lower forward: both show page 3
    assert page.evaluate(PAGES) == ['3', '3'], width
    expect(rows).to_have_count(23)
    expect(after).to_be_disabled()
    before.focus()
    page.keyboard.press('Enter')                        # the keyboard keeps its place
    assert page.evaluate(PAGES) == ['2', '2'], width
    expect(before).to_be_focused()
    page.keyboard.press('Enter')
    expect(after).to_be_focused()                       # first page: "back" ended, focus moves to "next"
    page.locator('#resultsPageSize').select_option('100')
    expect(rows).to_have_count(100)
    assert page.evaluate(PAGES) == ['1', '1'], width
    page.evaluate('window.scrollTo(0,0)')
    shot(page, 'results-top', width)
    toggle = page.locator('[data-results-filter-toggle]')
    if toggle.is_visible():
        toggle.click()
    small = page.evaluate("""least=>[...document.querySelectorAll('#routePanel :is(.results-pagination,.results-filter-shell,.results-sport-tabs) :is(button,select,summary)')]
      .filter(n=>n.offsetWidth&&n.checkVisibility()).map(n=>{const r=n.getBoundingClientRect();return [n.id||n.className||n.textContent,r.width,r.height]}).filter(r=>r[1]<least-.5||r[2]<least-.5)""", 44 if touch else 24)
    assert not small, (width, small)
    page.locator('#resultsDateRange').click()
    days = page.locator('#resultsRangeDialog [data-range-day]').evaluate_all('n=>n.map(e=>{const r=e.getBoundingClientRect();return [r.width,r.height]})')
    least = 44 if touch else 24
    assert len(days) >= 28 and all(w >= least - .5 and h >= least - .5 for w, h in days), (width, days[:2])
    assert page.locator('#resultsRangeDialog').evaluate('n=>n.scrollWidth<=n.clientWidth+1'), width
    shot(page, 'results-calendar', width)
    page.locator('[data-range-close]').click()
    assert page.evaluate('document.documentElement.scrollWidth<=innerWidth+1'), width
    # One page needs no second pager.
    page.evaluate("()=>{resultsTest.state.feed.results=resultsTest.state.feed.results.slice(0,20);resultsTest.state.resultsPage=0;resultsTest.renderRoute('results')}")
    expect(upper).to_have_count(0)
    # Table tennis and handball use the same control with their own page number.
    for sport in ('tt', 'hb'):
        html = page.evaluate("s=>resultsTest.topResultsPager(51,100,120,1,3,s+'-page')", sport)
        assert html.count(f'data-{sport}-page="') == 2 and 'disabled' not in html
    assert not errors, errors
    context.close()
    print('PASS results top pager', width)


if __name__ == '__main__':
    with sync_playwright() as pw:
        chromium = pw.chromium.launch(executable_path=browser_path())
        for size in (360, 390, 768, 1280, 1440):
            check(chromium, size)
        chromium.close()
