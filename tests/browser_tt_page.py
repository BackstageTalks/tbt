"""Table tennis: #tt mirrors the home page, #resultstt the results page, Admin sets the cards. Fixtures only."""
import os
from urllib.parse import urlparse
from browser_daily_hub_visible_count_2019 import SCENARIO, ORIGIN, WEB, static_route, browser_path, sync_playwright


def route_request(route):
    if urlparse(route.request.url).path != '/app.js':
        return static_route(route)
    source = (WEB / 'app.js').read_text(encoding='utf-8')
    route.fulfill(content_type='application/javascript', body=source.replace(
        '  boot();', '  window.countTest={bratislavaBettingDayKey,state,renderDailyHub,setRoute,renderAdminRoute,wireAdmin};\n  boot();'))


MOCK = """() => {document.querySelectorAll('dialog[open]').forEach(d=>d.close());
  document.querySelector('#bootSplash')?.remove();document.querySelector('#cookieConsent')?.remove();
  document.querySelector('#appShell').hidden=false;countTest.state.route='predictions';document.body.classList.add('blinq-home');}"""
DATA = """() => {
  const day=countTest.bratislavaBettingDayKey(Date.now(),6),base=Date.parse(day+'T10:00:00Z');
  const row=(i,o={})=>({players:['Adam Novák '+i,'Karol Malý'],side:i%2,rank:i+1,start:new Date(base+i*600000).toISOString(),
    observed:new Date(Date.now()-600000).toISOString(),book:'Niké SK',price:1.8,probability:.68,score:null,...o});
  const soon=new Date(Date.now()+600000).toISOString();
  const today=[row(0,{score:[3,1]}),row(1,{score:[3,0]}),row(2,{start:soon}),row(3,{added:true}),
    row(4,{added:true,book:'Fortuna SK',price:1.75,books:[{book:'Fortuna SK',price:1.7},{book:'Niké SK',price:1.8},{book:'Tipsport',price:1.75}]})];
  const old=Array.from({length:60},(_,i)=>row(i,{players:['Starý '+i,'Súper'],side:0,score:i%2?[3,2]:[1,3],start:new Date(base-(3+i%20)*86400000).toISOString()}));
  const winner=(i,o={})=>{const {price,book,added,...p}=row(i,{books:[],probability:.86,...o});return p;};
  const winners=[winner(0,{score:[3,1],books:[{book:'Niké SK',price:1.12}]}),winner(1,{score:[3,0]}),winner(2,{start:soon}),winner(7,{rank:4,books:[{book:'Niké SK',price:1.1},{book:'Tipsport',price:1.2}]})];
  BlinqAuth.ttBoard=async()=>({day,items:today,winners});
  BlinqAuth.ttResults=async()=>({day,hours:null,winners,items:[row(6,{players:['Nočný','Zápas'],start:new Date(base+16*3600000).toISOString()}),...today,...old,row(9,{players:['Zrušený','X'],excluded:true})]});}"""


def main():
    names = "[...document.querySelectorAll('#dailyHubTabs [role=tab]')].map(n=>n.querySelector('.daily-hub-tab-copy').textContent.trim())"
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True, executable_path=browser_path())
        folder = os.getenv('BLINQ_SHOTS')
        for width in (320, 390, 768, 1000, 1440):
            page = browser.new_page(viewport=dict(width=width, height=950))
            page.route("**/*", route_request)
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))

            def shot(name):
                if folder:
                    page.evaluate('scrollTo(0,0)')
                    page.screenshot(path=f'{folder}/tt-{name}-{width}.png')

            page.goto(ORIGIN + "/index.html?lang=sk", wait_until="networkidle")
            page.evaluate(MOCK)
            page.evaluate(SCENARIO, 'elite')
            page.evaluate("countTest.state.ui.elements.SIDEBAR_RESULTS.access.elite='active'")
            page.evaluate(DATA)
            home = page.evaluate(names)
            assert 'TT' not in home and len(home) > 5
            shot('home')

            # The TT page has the same cards, banner and KPI layout as the home page.
            page.evaluate("document.querySelector('#ttNavLink').click()")
            page.wait_for_selector('[data-tt-rank="5"]')
            assert page.url.endswith('#tt') and page.title() == 'Stolný tenis · BlinQ'
            markets = ['EXTRA', 'DAILY', 'SETY', 'BODY', 'BODY 1. SET', 'HANDICAP', 'HANDICAP 1. SET']
            cards = ['EXTRA', 'DAILY']  # markets without published predictions stay off the web
            assert page.evaluate(names) == cards
            assert page.locator('#dashboardHero').is_visible() and page.locator('#dashboardKpis').is_visible()
            assert {t.strip().lower() for t in page.locator('.tt-detail').all_inner_texts()} == {'detail'}
            assert [page.locator(f'.tt-detail.is-{k}').get_attribute('aria-label') for k in ('win', 'loss')] == ['Detail · VÝHRA', 'Detail · PREHRA']
            colours = page.evaluate("['win','loss','pending'].map(k=>getComputedStyle(document.querySelector('.tt-detail.is-'+k)).color)")
            assert colours == ['rgb(97, 238, 176)', 'rgb(255, 144, 144)', 'rgb(169, 194, 185)'], (width, colours)
            assert '0.80u' not in page.locator('#dailyHubBody').inner_text().lower()
            assert page.locator('[data-tt-rank] .is-added:visible').all_text_contents() == ['DOPLNENÉ'] * 2
            assert page.locator('[data-tt-rank="5"] .tt-book-dot').count() == 3
            assert page.locator('[data-tt-rank="5"] .hub-number-stack strong').evaluate("n=>n.lastChild.classList.contains('sk-marks')")
            assert '~1.75' in page.locator('[data-tt-rank="5"]').inner_text() and '~' not in page.locator('[data-tt-rank="1"]').inner_text()
            assert page.locator('[data-tt-rank="5"] .hub-number-stack strong').evaluate("n=>{const r=document.createRange();r.selectNodeContents(n);const a=r.getBoundingClientRect(),b=n.closest('td').getBoundingClientRect();return a.left>=b.left&&a.right<=b.right}"), width
            # The dots stay beside the odds, also with the "~" of an average; they never drop onto Detail.
            for rank in (3, 5):
                assert page.locator(f'[data-tt-rank="{rank}"] .hub-number-stack strong').evaluate("""n=>{const r=document.createRange();r.selectNode(n.firstChild);
                  const t=r.getBoundingClientRect(),d=n.querySelector('.sk-marks').getBoundingClientRect(),c=n.closest('td').getBoundingClientRect();
                  return d.left>=t.right&&d.top<t.bottom-3&&d.right<=c.right+.5&&t.left>=c.left-.5}"""), (width, rank)
            assert 'priem' not in page.locator('#dailyHubBody').inner_text().lower()
            for cell in page.locator('.tt-detail').all():
                assert cell.evaluate("n=>{const a=n.getBoundingClientRect(),b=n.closest('td').getBoundingClientRect();return a.right<=b.right+1&&n.scrollWidth<=n.clientWidth+1}"), width
            kpi = page.locator('#dashboardKpis').inner_text()
            assert '50.0%' in kpi and '-10.0%' in kpi, kpi
            assert ' – ' not in kpi and '0.20u' not in kpi and 'Za 30 dní' in kpi, kpi  # only the period, as on tennis
            shot('offer')
            for rank in (1, 2, 5):
                button = page.locator(f'[data-tt-rank="{rank}"] [data-tt-detail]')
                button.scroll_into_view_if_needed()
                button.click()
                bubble = page.locator('#ttPopover')
                b, a = bubble.bounding_box(), button.bounding_box()
                assert b['x'] >= 0 and b['x'] + b['width'] <= width and b['height'] < 330
                gap = b['y'] - (a['y'] + a['height']) if b['y'] > a['y'] else a['y'] - (b['y'] + b['height'])
                assert 0 <= gap <= 12, (width, rank, a, b)
                if rank < 5:
                    kind, score, units = [('win', '3 : 1', '+0.80u'), ('loss', '0 : 3', '-1.00u')][rank - 1]
                    toned = bubble.locator(f'strong.is-{kind}').all_inner_texts()
                    assert toned[0].endswith(score) and toned[1] == units, toned
                    assert 'zachyten' not in bubble.inner_text()
                    if folder:
                        page.screenshot(path=f'{folder}/tt-detail{rank}-{width}.png')
                    page.keyboard.press('Escape')
            text = bubble.inner_text()
            assert '1.80' in text and '1.70' in text and '1.75' in text and 'Niké' not in bubble.inner_html()
            page.keyboard.press('Escape')
            # Winner predictions: odds only as information, no units anywhere.
            page.locator('[data-tt-view=winner]').evaluate('n=>n.click()')
            assert page.locator('[data-tt-rank]').count() == 4
            assert [page.locator(f'[data-tt-rank="{n}"] .hub-number-stack strong').inner_text().strip() for n in (1, 2, 4)] == ['1.12', '—', '~1.15']
            # No price before the start is explained; a finished match keeps the dash.
            empty = page.locator('[data-tt-rank="3"] .tt-no-price')
            assert empty.inner_text() == 'ešte nevypísaný'
            assert empty.evaluate("n=>{const a=n.getBoundingClientRect(),b=n.closest('td').getBoundingClientRect();return a.width>0&&a.left>=b.left-1&&a.right<=b.right+1&&a.top>=b.top-1&&a.bottom<=b.bottom+1}"), width
            page.locator('[data-tt-rank="3"] [data-tt-detail]').click()
            assert 'ešte nevypísaný' in page.locator('#ttPopover').inner_text()
            page.keyboard.press('Escape')
            shot('winner')
            button = page.locator('[data-tt-rank="1"] [data-tt-detail]')
            button.scroll_into_view_if_needed()
            button.click()
            text = page.locator('#ttPopover').inner_text()
            assert '3 : 1' in text and 'Jednotky' not in text and page.locator('#ttPopover strong.is-win').count() == 1, text
            page.keyboard.press('Escape')
            # Three of its matches are picks too; each match counts once.
            assert page.locator('#dashboardKpis .dashboard-kpi strong').first.inner_text() == '6'
            page.locator('[data-tt-view=daily]').evaluate('n=>n.click()')
            assert page.evaluate('document.documentElement.scrollWidth<=innerWidth+1')

            # Results: a subpage of the Results route in the same table.
            link = page.locator('.tt-results-link')
            assert link.is_visible() == (width > 900)      # phones open Results from the header
            link.evaluate('n=>n.click()')
            page.wait_for_selector('[data-tt-result]')
            assert page.url.endswith('#resultstt') and page.locator('[data-results-sport].active').inner_text().strip() == 'TT'
            page.locator('#ttCategory').evaluate("n=>{n.value='daily';n.dispatchEvent(new Event('change'))}")
            # Today is the betting day; the late night pick before 06:00 belongs to it.
            assert page.locator('[data-tt-result]').count() == 3 and not page.locator('.result-pending').count()  # open matches stay out
            assert '/7' in page.locator('#routePanel').inner_text()
            assert 'Niké' not in page.locator('#routePanel').inner_html()
            assert page.locator('#ttWindow option').evaluate_all('o=>o.map(x=>x.value)') == ['today', 'all', '2', '3', '7', '10', '14', '30', '90', '365', 'custom']
            assert page.locator('.results-betting-day-toggle').count() == 0
            if page.locator('[data-tt-filter-toggle]').is_visible():
                page.locator('[data-tt-filter-toggle]').click()
            page.locator('#ttWindow').select_option('30')
            assert page.locator('[data-tt-result]').count() == 50
            page.evaluate("document.querySelectorAll('.results-filter-shell:not(.is-open)').forEach(n=>n.classList.add('keep'))")
            shot('results')
            assert page.locator('[data-tt-page="1"]').count() == 2  # above and below the list
            page.locator('.results-pagination-top [data-tt-page="1"]').click()
            assert page.locator('[data-tt-result]').count() == 13
            if page.locator('[data-tt-filter-toggle]').is_visible():
                page.locator('[data-tt-filter-toggle]').click()
            assert page.locator('#ttCategory option').evaluate_all('o=>o.map(x=>x.value)') == ['all', 'daily', 'winner']
            page.locator('#ttCategory').select_option('winner')
            assert page.locator('[data-tt-result]').count() == 2
            assert page.locator('.result-units').all_inner_texts() == ['—'] * 2
            panel = page.locator('#routePanel').inner_text()
            # The lost pick without any bookmaker price is void; its score stays.
            assert '1-0-1' in panel and '100.0%' in panel and 'ROI' not in panel
            unpriced = page.locator('[data-tt-result].result-void')
            assert unpriced.count() == 1 and 'VOID' in unpriced.inner_text() and '0 : 3' in unpriced.inner_text() and 'kurz iba live' in unpriced.inner_text()
            assert unpriced.locator('.result-status b').evaluate('n=>getComputedStyle(n).color') == 'rgb(201, 154, 255)'
            shot('results-winner')
            page.locator('#ttCategory').select_option('daily')
            page.locator('#resultsDateRange').click()
            page.locator('#resultsRangeDialog [aria-current=date]').click()
            page.locator('#resultsRangeDialog [data-range-apply]').click()
            assert page.locator('[data-tt-result]').count() == 3 and page.locator('#ttWindow').input_value() == 'custom'
            assert page.evaluate('document.documentElement.scrollWidth<=innerWidth+1')
            page.locator('[data-results-sport=results]').click()
            assert page.url.endswith('#results') and not page.locator('[data-tt-result]').count()
            page.go_back()
            page.wait_for_selector('[data-tt-result]')
            page.evaluate("document.querySelector('.reference-navigation [data-route=results]').click()")
            assert page.url.endswith('#results') and not page.locator('[data-tt-result]').count()

            # Admin: name, switch and level access of each card.
            page.evaluate("""()=>{const h=countTest,s=h.state;s.feed.account={status:'active',plan:'goat',is_admin:true,role:'admin'};s.adminTab='ttpage';
              document.body.classList.remove('blinq-home');document.body.classList.add('blinq-admin');s.route='admin';
              const host=document.querySelector('#routePanel');host.hidden=false;host.innerHTML=h.renderAdminRoute();h.wireAdmin();}""")
            assert page.locator('[data-admin-tt-row]').count() == len(markets) + 1
            shot('admin')
            page.locator('[data-admin-tt=label][data-admin-tt-card=daily]').fill('TOP 2')
            page.locator('[data-admin-tt=label][data-admin-tt-card=daily]').press('Tab')
            page.locator('[data-admin-tt=enabled][data-admin-tt-card=handicap]').uncheck()
            page.locator('[data-admin-tt-card=daily][data-admin-tt-plan=elite]').select_option('2')
            assert page.locator('[data-admin-tt-card=winner][data-admin-tt-plan=elite]').input_value() == '2'  # follows TOP
            page.locator('[data-admin-tt-card=winner][data-admin-tt-plan=elite]').select_option('locked')
            page.locator('[data-admin-tt-card=sets][data-admin-tt-plan=elite]').select_option('locked')
            page.locator('[data-admin-tt-card=points][data-admin-tt-plan=elite]').select_option('hidden')
            page.locator('[data-admin-tt-card=results][data-admin-tt-plan=elite]').select_option('locked')
            headings = page.locator('.admin-nav-groupname').all_text_contents()
            assert 'Stolný tenis' in headings, headings
            page.evaluate("()=>{countTest.state.adminTab='ttkpi';document.querySelector('#routePanel').innerHTML=countTest.renderAdminRoute();countTest.wireAdmin();}")
            page.wait_for_function("document.querySelector('[data-admin-tt-slot=\"1\"] .admin-dashboard-slot-preview strong')?.textContent==='50.0%'")
            page.locator('[data-admin-tt=kpi-metric][data-admin-tt-index="2"]').select_option('units')
            page.locator('[data-admin-tt=kpi-period][data-admin-tt-index="1"]').select_option('7')
            page.locator('[data-admin-tt=kpi-period][data-admin-tt-index="3"]').select_option('auto')
            page.locator('[data-admin-tt=kpi-caption][data-admin-tt-index="3"]').uncheck()
            shot('kpi')
            page.locator('[data-admin-tt=kpi-fourth]').uncheck()
            hub = page.evaluate("countTest.state.ui.dashboard.tt_hub")
            assert hub['kpi_cards'] == [{'metric': 'today_picks', 'period': 'today'}, {'metric': 'success', 'period': '7'}, {'metric': 'units', 'period': '30'}, {'metric': 'roi', 'period': 'auto'}]
            assert hub['kpi_captions'] == [True, True, True, False] and hub['fourth_card'] is False
            assert page.evaluate("countTest.state.ui.dashboard.tt_hub.tabs") == {
                'daily': {'enabled': True, 'label': 'TOP 2', 'plans': {'elite': 2}}, 'handicap': {'enabled': False, 'label': '', 'plans': {}},
                'sets': {'enabled': True, 'label': '', 'plans': {'elite': 'locked'}}, 'winner': {'enabled': True, 'label': '', 'plans': {'elite': 'locked'}}, 'points': {'enabled': True, 'label': '', 'plans': {'elite': 'hidden'}},
                'results': {'enabled': True, 'label': '', 'plans': {'elite': 'locked'}}}
            assert page.evaluate('document.documentElement.scrollWidth<=innerWidth+1')

            # Zobrazenie switches TT for one level; an older "from Platinum up" setting becomes separate switches.
            # Without access the cards, results and the icon are locked.
            open_admin = "([tab,plan])=>{const h=countTest,s=h.state;s.adminTab=tab;s.adminLayoutView='access';s.adminPlan=plan;document.querySelector('#routePanel').innerHTML=h.renderAdminRoute();h.wireAdmin();}"
            switch = page.locator('[data-admin-display-access=table_tennis]')
            page.evaluate("()=>{countTest.state.ui.dashboard.tt_hub.min_plan='legend';}")
            page.evaluate(open_admin, ['layout', 'elite'])
            assert not switch.is_checked()
            switch.check()
            assert page.evaluate("countTest.state.ui.dashboard.tt_hub.access") == {'rookie': False, 'pro': False, 'elite': True, 'legend': True, 'goat': True}
            assert page.evaluate("countTest.state.ui.dashboard.tt_hub.min_plan") is None
            assert switch.is_checked()
            switch.uncheck()
            # TT results have their own switch and history for each level; tennis does not move them.
            history = page.locator('[data-admin-display-tt-history]')
            results = page.locator('[data-admin-display-access=tt_results]')
            saved = page.evaluate("JSON.stringify([countTest.state.ui.dashboard.results_history_window,countTest.state.ui.dashboard.tt_hub])")
            tennis = page.locator('[data-admin-display-history]')
            assert not results.is_checked() and history.is_disabled() and 'Ako tenis' not in history.inner_text()
            results.check()
            assert page.evaluate("countTest.state.ui.dashboard.tt_hub.tabs.results.plans") == {'elite': 'all'} and history.is_enabled()
            before = history.input_value()
            assert before == tennis.input_value()
            tennis.select_option('3d')
            assert tennis.input_value() == '3d' and history.input_value() == before
            history.select_option('24h')
            assert page.evaluate("countTest.state.ui.dashboard.tt_hub.history") == {'elite': '24h'} and history.input_value() == '24h'
            shot('admin-access')
            assert tennis.input_value() == '3d'
            results.uncheck()
            assert page.evaluate("countTest.state.ui.dashboard.tt_hub.tabs.results.plans") == {'elite': 'locked'} and history.is_disabled()
            # The card switched off for everyone opens for the chosen level only.
            page.evaluate("()=>{countTest.state.ui.dashboard.tt_hub.tabs.results={enabled:false};}")
            page.evaluate(open_admin, ['layout', 'elite'])
            assert not results.is_checked()
            results.check()
            assert page.evaluate("countTest.state.ui.dashboard.tt_hub.tabs.results") == {'enabled': True, 'plans': {'rookie': 'hidden', 'pro': 'hidden', 'elite': 'all', 'legend': 'hidden', 'goat': 'hidden'}}
            page.evaluate("s=>{[countTest.state.ui.dashboard.results_history_window,countTest.state.ui.dashboard.tt_hub]=JSON.parse(s);}", saved)
            assert page.evaluate('document.documentElement.scrollWidth<=innerWidth+1')
            page.evaluate(open_admin, ['layout', 'legend'])
            assert switch.is_checked()
            page.evaluate(open_admin, ['ttpage', 'elite'])
            assert 'Gold' in page.locator('[data-admin-tt-access]').inner_text()
            assert page.locator('[data-admin-tt-card=daily][data-admin-tt-plan=elite]').is_disabled()
            assert page.locator('[data-admin-tt-card=daily][data-admin-tt-plan=legend]').is_enabled()
            shot('admin-level')
            page.evaluate("""()=>{countTest.state.feed.account={status:'active',plan:'elite'};window.openBoard=BlinqAuth.ttBoard;
              BlinqAuth.ttBoard=async()=>{const b=await openBoard();return {...b,items:[],winners:[],locked:b.items.length};};
              const now=Date.now;Date.now=()=>now()+61000;document.body.classList.remove('blinq-admin');countTest.setRoute('predictions');}""")
            # Without access the header has no TT icon; its link from the logo menu names the first level with access.
            icon = page.locator('#ttNavLink')
            page.wait_for_function("document.querySelector('#ttNavLink').dataset.upgradePlan==='legend'&&document.querySelector('#ttNotifyButton').dataset.upgradePlan==='legend'")
            assert not icon.is_visible()
            page.locator('.header-top>.brand').click()
            page.locator('#bqm-dialog nav').get_by_role('button', name='Stolný tenis 🔒', exact=True).click()
            hint, logo = page.locator('#accessHint').bounding_box(), page.locator('.header-top>.brand').bounding_box()
            assert (page.viewport_size['width'] <= 720 or logo['y'] + logo['height'] - 2 <= hint['y'] <= 140) and abs(hint['x'] - logo['x']) < 200 and hint['x'] + hint['width'] <= page.viewport_size['width'], (hint, logo)
            assert page.locator('#accessHint').is_visible() and 'PLATINUM' in page.locator('#accessHint').inner_text().upper()
            assert page.evaluate("location.hash") != '#tt' and not page.evaluate("document.body.classList.contains('blinq-tt')")
            shot('icon-locked')
            # No level above has TT: no upgrade is offered.
            page.evaluate("()=>{const h=countTest.state.ui.dashboard.tt_hub;window.ttAccess=h.access;h.access={rookie:true,pro:true,elite:false,legend:false,goat:false};document.querySelector('#accessHint').hidden=true;document.querySelector('#ttNavLink').click();}")
            assert not page.locator('#accessHint').is_visible() and page.evaluate("location.hash") != '#tt'
            page.evaluate("()=>{countTest.state.ui.dashboard.tt_hub.access=ttAccess;}")
            # A direct link still shows only locked rows.
            page.evaluate("countTest.setRoute('tt')")
            page.wait_for_function("document.querySelectorAll('#dailyHubBody .hub-row-locked').length>0&&!document.querySelector('[data-tt-rank]')")
            page.wait_for_function("document.querySelector('#ttNavLink').classList.contains('is-tt-locked')")
            assert page.locator('#ttNavLink .comparator-access-lock').is_visible() == page.locator('#ttNavLink').is_visible()
            shot('page-locked')
            page.evaluate("()=>{BlinqAuth.ttBoard=openBoard;delete countTest.state.ui.dashboard.tt_hub.access;}")

            # A member sees two of five rows, three locks and no results.
            page.evaluate("""()=>{countTest.state.feed.account={status:'active',plan:'elite'};const all=BlinqAuth.ttBoard;
              BlinqAuth.ttBoard=async()=>{const b=await all();return {...b,items:b.items.slice(0,2),locked:3,winners:[],winners_locked:4};};
              const now=Date.now;Date.now=()=>now()+61000;document.querySelector('#ttNavLink').click();}""")
            page.wait_for_function("document.querySelectorAll('#dailyHubBody .hub-row-locked').length===3&&document.querySelectorAll('[data-tt-rank]').length===2")
            tabs = page.evaluate(names)
            assert tabs[0].startswith('TOP 2') and len(tabs) == 2
            assert page.locator('[data-tt-view=winner].is-locked').count() == 1 and not page.locator('[data-tt-view=sets]').count()
            assert '%' not in page.locator('#dashboardKpis').inner_text()
            shot('locked')
            # A level with one day of history does not get a 7 day caption.
            page.evaluate("""()=>{countTest.state.ui.dashboard.tt_hub.tabs.results.plans.elite='all';const all=BlinqAuth.ttResults;
              BlinqAuth.ttResults=async()=>({...await all(),hours:24});const now=Date.now;Date.now=()=>now()+61000;document.querySelector('#ttNavLink').click();}""")
            page.wait_for_function("/%\\s*Dnes/.test(document.querySelector('#dashboardKpis').textContent)")
            assert page.locator('#dashboardKpis .dashboard-kpi').count() == 3 and 'YIELD' in page.locator('#dashboardKpis').inner_text()
            page.evaluate("countTest.state.ui.dashboard.tt_hub.tabs.results.plans.elite='locked'")
            page.evaluate("countTest.setRoute('resultstt')")
            assert not page.locator('[data-tt-result]').count() and 'členstva' in page.locator('#routePanel').inner_text()
            page.evaluate("document.querySelector('.reference-navigation [data-route=predictions]').click()")
            assert page.evaluate(names) == home and not page.locator('.tt-results-link').count()

            # A day without a pick opens on the predictions; the morning says when the first ones arrive.
            page.evaluate("()=>{countTest.state.ui.dashboard.tt_hub={tabs:{}};}")
            for hour, winners, view, text in (('08', 0, 'daily', '10:00'), ('14', 0, 'daily', '1,50'), ('14', 3, 'winner', '')):
                fresh = browser.new_page(viewport=dict(width=width, height=950))
                fresh.route("**/*", route_request)
                fresh.clock.install(time=f'2026-12-23T{hour}:30:00+01:00')
                fresh.goto(ORIGIN + "/index.html?lang=sk", wait_until="networkidle")
                fresh.evaluate(MOCK)
                fresh.evaluate(SCENARIO, 'elite')
                fresh.evaluate(DATA)
                fresh.evaluate("n=>{const all=BlinqAuth.ttBoard;BlinqAuth.ttBoard=async()=>{const b=await all();return {...b,items:[],winners:b.winners.slice(0,n)};};document.querySelector('#ttNavLink').click();}", winners)
                fresh.wait_for_function("v=>document.querySelector('[data-tt-view][aria-selected=true]')?.dataset.ttView===v&&!/Načítavam/.test(document.querySelector('#dailyHubEmpty').textContent)", arg=view)
                assert fresh.locator('[data-tt-rank]').count() == winners
                assert text in fresh.locator('#dailyHubEmpty').inner_text(), (hour, fresh.locator('#dailyHubEmpty').inner_text())
                if folder:
                    fresh.screenshot(path=f'{folder}/tt-empty{hour}{winners}-{width}.png')
                fresh.close()
            assert not errors, errors
            page.close()
            print('PASS', width)


if __name__ == '__main__':
    main()
