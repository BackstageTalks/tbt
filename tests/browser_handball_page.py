"""Handball: off until Admin turns it on, then #handball, #resultshandball, icon after TT and Admin cards. Fixtures only."""
import os
from browser_tt_page import MOCK, ORIGIN, SCENARIO, browser_path, route_request, sync_playwright

DATA = """() => {
  const day=countTest.bratislavaBettingDayKey(Date.now(),6),base=Date.parse(day+'T10:00:00Z');
  const row=(i,o={})=>({league:'de-hbl',players:['Füchse Berlin','SC Magdeburg '+i],side:0,rank:i+1,start:new Date(base+i*600000).toISOString(),
    observed:new Date(Date.now()-600000).toISOString(),price:1.4,probability:.78,score:null,...o});
  const top=[row(0,{score:[31,25],book:'Niké SK'}),row(1,{score:[28,28],league:'fr-starligue'}),row(2,{league:'dk-herreligaen',side:1,price:1.85,book:'Tipsport',start:new Date(Date.now()+600000).toISOString()}),row(3,{added:true,book:'Fortuna SK',league:'es-asobal'})];
  const old=Array.from({length:60},(_,i)=>row(i,{players:['Starý '+i,'Súper'],...(i===59?{league:'pl-women'}:{}),score:i%5?[30,25]:[22,30],start:new Date(base-(3+i%20)*86400000).toISOString()}));
  const goals=[row(0,{line:57.5,side:1,price:1.9,score:[31,25]})];
  window.hbCalls=0;
  BlinqAuth.ttBoard=async()=>({day,items:[],winners:[]});BlinqAuth.ttResults=async()=>({day,hours:null,items:[],winners:[]});
  BlinqAuth.handballBoard=async()=>{window.hbCalls++;return {day,total:4,cards:{daily:{items:top,locked:0},goals:{items:goals,locked:0}}};};
  BlinqAuth.handballResults=async()=>({day,hours:null,cards:{daily:[...top,...old],goals}});}"""
HUB = "hub=>{countTest.state.ui.dashboard.handball_hub=hub;countTest.setRoute('predictions',false);}"
ADMIN = """([tab,plan])=>{const h=countTest,s=h.state;s.feed.account={status:'active',plan:'goat',is_admin:true,role:'admin'};s.route='admin';s.adminTab=tab;s.adminPlan=plan;
  document.body.classList.add('blinq-admin');const host=document.querySelector('#routePanel');host.hidden=false;document.querySelector('#predictionsView').hidden=true;host.innerHTML=h.renderAdminRoute();h.wireAdmin();}"""

SETTLED = 2  # of the four matches of today


def main():
    folder = os.getenv('BLINQ_SHOTS')
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True, executable_path=browser_path())
        for width in (320, 360, 375, 390, 768, 1000, 1440):
            page = browser.new_page(viewport=dict(width=width, height=950))
            page.route("**/*", route_request)
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            icon = '#hbNavLink'

            def shot(name, full=False):
                if folder:
                    page.evaluate('scrollTo(0,0)')
                    page.screenshot(path=f'{folder}/hb-{name}-{width}.png', full_page=full)

            page.goto(ORIGIN + "/index.html?lang=sk", wait_until="networkidle")
            page.evaluate(MOCK)
            page.evaluate(SCENARIO, 'elite')
            page.evaluate("countTest.state.ui.elements.SIDEBAR_RESULTS.access.elite='active'")
            page.evaluate(DATA)

            # Off: no icon, no page, no request, no results tab.
            page.evaluate(HUB, {})
            assert not page.locator(icon).is_visible()
            page.evaluate("countTest.setRoute('handball')")
            assert page.url.endswith('#predictions') and page.evaluate("window.hbCalls") == 0
            page.evaluate("countTest.setRoute('results')")
            assert 'Hádzaná' not in page.locator('#routePanel').inner_text()

            # On: the icon stands right after TT.
            page.evaluate(HUB, {"enabled": True})
            # Every icon at once: logo and profile stay on the screen, the icons between them scroll.
            page.evaluate("['insightShortcut','topUpgradeButton','insightBell'].forEach(i=>document.getElementById(i).hidden=false)")
            right = page.locator('#headerIconRail,#profileShell').evaluate_all("n=>Math.max(...n.map(x=>x.getBoundingClientRect().right))")
            assert right <= width, (width, right)
            page.locator(icon).scroll_into_view_if_needed()
            tt = page.locator('#ttNavLink').bounding_box()
            box = page.locator(icon).bounding_box()
            assert -1 <= box['x'] - tt['x'] - tt['width'] < 40 and abs(box['y'] - tt['y']) < 3, (width, tt, box)
            assert min(box['width'], box['height']) >= 44 and box['x'] + box['width'] <= width
            page.locator(icon).click()
            page.wait_for_selector('[data-hb-rank="4"]')
            assert page.url.endswith('#handball') and page.title() == 'Hádzaná · BlinQ'
            assert page.locator('#dailyHub .daily-title-group h2').inner_text() == 'Hádzaná'
            page.wait_for_function("document.querySelectorAll('.hb-has-logo img').length>3&&[...document.querySelectorAll('.hb-has-logo img')].filter(x=>x.getBoundingClientRect().top<innerHeight).every(x=>x.naturalWidth>0)")
            assert page.locator('[data-hb-rank="1"] .hb-team-badge.hb-has-logo').count() == 1  # the unknown team keeps its initials
            assert page.locator('#dailyHubBody img[src^="http"]').count() == 0
            tabs = page.locator('#dailyHubTabs [role=tab] .daily-hub-tab-copy').all_inner_texts()
            assert tabs == ['TOP', 'U/O'], tabs
            assert page.locator('#hbNavLink.active').count() == 1 and page.locator('#ttNavLink.active').count() == 0
            assert [page.locator('.tt-detail.is-' + k).count() for k in ('win', 'loss', 'pending')] == [1, 1, 2]  # a draw loses
            assert '1.85' in page.locator('[data-hb-rank="3"]').inner_text()
            dots = page.locator('#dailyHubBody .tt-book-dot').evaluate_all('n=>n.map(x=>getComputedStyle(x).backgroundColor)')
            assert dots == ['rgb(255, 146, 43)', 'rgb(69, 157, 255)', 'rgb(255, 218, 53)'], dots  # Niké, Tipsport, Fortuna; row 2 has no name
            kpi = page.locator('#dashboardKpis').inner_text()
            assert page.locator('#dashboardKpis .dashboard-kpi').count() == 4 and '79.0%' in kpi and 'PRIEMERNÝ KURZ' in kpi.upper() and '1.40' in kpi and 'VYHODNOTENÉ' not in kpi.upper() and ' – ' not in kpi, kpi
            shot('offer')
            page.locator('[data-hb-rank="1"] [data-tt-detail]').click()
            text = page.locator('#ttPopover').inner_text()
            assert '31 : 25' in text and '60 min' in text and '+0.40u' in text, text
            page.keyboard.press('Escape')
            page.locator('[data-hb-view=goals]').evaluate('n=>n.click()')
            assert 'Menej ako 57.5' in page.locator('[data-hb-rank="1"]').inner_text()
            page.locator('[data-hb-rank="1"] [data-tt-detail]').click()
            assert '+0.90u' in page.locator('#ttPopover').inner_text()
            page.keyboard.press('Escape')
            assert page.evaluate('document.documentElement.scrollWidth<=innerWidth+1')

            link = page.locator('.tt-results-link')
            assert link.is_visible() == (width > 900)      # phones open Results from the header
            link.evaluate('n=>n.click()')
            page.wait_for_selector('[data-hb-result]')
            assert page.url.endswith('#resultshandball') and page.locator('.results-sport-tabs .active').inner_text().strip() == 'Hádzaná'
            assert page.locator('[data-hb-result]').count() == SETTLED+1 and not page.locator('.result-pending').count()  # open matches stay out
            if page.locator('[data-tt-filter-toggle]').is_visible():
                page.locator('[data-tt-filter-toggle]').click()
            page.locator('#hbWindow').select_option('30')
            assert page.locator('[data-hb-result]').count() == 50
            assert page.locator('[data-hb-page="1"]').count() == 2  # above and below the list
            page.locator('.results-pagination-top [data-hb-page="1"]').click()
            assert page.locator('[data-hb-result]').count() == 11+SETTLED
            shot('results')
            if page.locator('[data-tt-filter-toggle]').is_visible():
                page.locator('[data-tt-filter-toggle]').click()
            assert page.locator('#hbLeague option').all_inner_texts() == ['Všetky', 'Bundesliga (GER)', 'Starligue (FRA)', 'ASOBAL (ESP)', 'Herreligaen (DEN)', 'Superliga Ž (POL)'], width
            for offer, count in (('added', 0), ('base', 50)):
                page.locator('#hbOffer').select_option(offer)
                assert page.locator('[data-hb-result]').count() == count, (offer, page.locator('[data-hb-result]').count())
            page.locator('#hbOffer').select_option('all')
            page.locator('#hbLeague').select_option('fr-starligue')
            assert page.locator('[data-hb-result]').count() == 1
            page.locator('#hbCategory').select_option('goals')
            assert page.evaluate('document.documentElement.scrollWidth<=innerWidth+1')
            page.locator('[data-results-sport=resultstt]').click()
            assert page.url.endswith('#resultstt') and not page.locator('[data-hb-result]').count()
            page.locator('[data-results-sport=results]').click()
            assert page.url.endswith('#results') and page.locator('.results-sport-tabs .active').inner_text().strip() == 'Tenis'
            page.evaluate("document.querySelector('#ttNavLink').click()")
            assert page.locator('#dailyHub .daily-title-group h2').inner_text() == 'Stolný tenis'
            assert page.locator('.tt-results-link').get_attribute('href') == '#resultstt'
            page.evaluate("document.querySelector('.reference-navigation [data-route=predictions]').click()")
            assert page.locator('#dailyHub .daily-title-group h2').inner_text() != 'Hádzaná' and page.locator('.tt-results-link').count() == 0

            # Empty days: tennis, TT and handball have the same boxes in the same places, and one icon is lit.
            page.evaluate("""()=>{const t=Date.now()+120000;Date.now=()=>t;const none=async()=>({day:'2026-01-01',total:0,items:[],winners:[],cards:{}});
              BlinqAuth.ttBoard=none;BlinqAuth.handballBoard=none;}""")
            boxes = {}
            for sport, link in dict(hb='#hbNavLink', tt='#ttNavLink', tennis='.reference-navigation [data-route=predictions]').items():
                page.evaluate("s=>document.querySelector(s).click()", link)
                page.wait_for_timeout(150)
                boxes[sport] = page.evaluate("[...document.querySelectorAll('#dashboardKpis,.dashboard-kpi,#dailyHub,.daily-tabs-row,#dailyHubHead')].map(n=>{const r=n.getBoundingClientRect();return [r.x,r.y+scrollY,r.width,n.id==='dailyHub'?0:r.height].map(Math.round)})")
                lit = page.locator('.reference-topbar :is(.nav-icon-link,.tt-notify-button).active').evaluate_all("n=>n.filter(x=>x.offsetWidth).map(x=>x.id||x.dataset.route)")
                assert lit == dict(tennis=['predictions'], tt=['ttNavLink'], hb=['hbNavLink'])[sport], (width, sport, lit)
                assert page.locator('#mobileTabs .active').count() == (sport == 'tennis'), (width, sport)
                shot('same-' + sport)
            assert boxes['tennis'] == boxes['tt'] == boxes['hb'], (width, boxes)

            # A level without access has the padlock and stays where it is.
            page.evaluate(HUB, {"enabled": True, "access": {"elite": False, "legend": True}})
            assert page.locator('#hbNavLink').evaluate("n=>n.classList.contains('is-tt-locked')&&n.dataset.upgradePlan") == 'legend'
            page.evaluate("document.querySelector('#hbNavLink').click()")
            assert not page.url.endswith('#handball')
            page.close()

            # Admin: the page switch, cards, levels, KPI and history end in a configuration the API accepts.
            if width in (390, 1440):
                page = browser.new_page(viewport=dict(width=width, height=950))
                page.route("**/*", route_request)
                page.on("pageerror", lambda e: errors.append(str(e)))
                page.goto(ORIGIN + "/index.html?lang=sk", wait_until="networkidle")
                page.evaluate(MOCK)
                page.evaluate(SCENARIO, 'elite')
                page.evaluate(DATA)
                page.evaluate("delete countTest.state.ui.dashboard.handball_hub")
                page.evaluate(ADMIN, ['hbpage', 'elite'])
                assert 'Vypnuté' in page.locator('[data-admin-hb-state]').inner_text()
                page.locator('[data-admin-hb=page]').check()
                assert 'Zapnuté' in page.locator('[data-admin-hb-state]').inner_text()
                page.locator('[data-admin-hb=plan][data-admin-hb-card=daily][data-admin-hb-plan=rookie]').select_option('1')
                page.locator('[data-admin-hb=label][data-admin-hb-card=goals]').fill('SÚČET')
                page.locator('[data-admin-hb=label][data-admin-hb-card=goals]').blur()
                shot('admin', True)
                page.evaluate(ADMIN, ['hbkpi', 'elite'])
                assert page.locator('[data-admin-hb=kpi-fourth]').is_checked()
                # The same indicators and default cards as table tennis; a saved "settled" card turns into one not shown yet.
                metrics = "a=>[...document.querySelectorAll(`[data-admin-${a}=kpi-metric]`)].map(n=>[n.value,[...n.options].map(o=>o.text)])"
                handball = page.evaluate(metrics, 'hb')
                page.evaluate("()=>{const d=countTest.state.ui.dashboard;window.ttHub=d.tt_hub;delete d.tt_hub;}")
                page.evaluate(ADMIN, ['ttkpi', 'elite'])
                assert len(handball) == 4 and handball == page.evaluate(metrics, 'tt'), handball
                page.evaluate("()=>{const d=countTest.state.ui.dashboard;d.tt_hub=window.ttHub;d.handball_hub.kpi_cards=['avg_odds','success','settled','roi'].map(metric=>({metric,period:'30'}));}")
                page.evaluate(ADMIN, ['hbkpi', 'elite'])
                assert [v for v, _ in page.evaluate(metrics, 'hb')] == ['avg_odds', 'success', 'today_picks', 'roi']
                page.locator('[data-admin-hb=kpi-fourth]').uncheck()
                page.locator('[data-admin-hb=kpi-period][data-admin-hb-index="1"]').select_option('7')
                shot('admin-kpi', True)
                page.evaluate(ADMIN, ['layout', 'elite'])
                if not page.locator('[data-admin-display-access=handball]').count():
                    page.locator('[data-admin-subtab="layout:access"]').click()
                page.locator('[data-admin-display-hb-history]').select_option('7d')
                page.locator('[data-admin-display-access=handball]').uncheck()
                hub = page.evaluate("countTest.state.ui.dashboard.handball_hub")
                from tbt.services.handball_board import card_rule, validate_cards
                validate_cards(hub)
                ui = {"dashboard": {"handball_hub": hub}}
                assert [card_rule(ui, 'daily', p) for p in ('rookie', 'pro', 'elite')] == [1, 'all', 'locked'], hub
                assert hub['history'] == {'elite': '7d'} and hub['fourth_card'] is False and hub['tabs']['goals']['label'] == 'SÚČET', hub
                assert page.evaluate('document.documentElement.scrollWidth<=innerWidth+1')
                page.close()
            assert not errors, errors
            print('PASS', width)
        browser.close()


if __name__ == '__main__':
    main()
