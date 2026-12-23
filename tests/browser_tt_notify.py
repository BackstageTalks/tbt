"""TT notices: settings switch, header icon, badge and return to off. No live credentials or sends."""
import os
from browser_daily_hub_visible_count_2019 import SCENARIO, route_request, ORIGIN, browser_path, sync_playwright

MOCK = """() => {document.querySelectorAll('dialog[open]').forEach(d=>d.close());
  document.querySelector('#bootSplash')?.remove();document.querySelector('#cookieConsent')?.remove();
  document.querySelector('#appShell').hidden=false;countTest.state.route='predictions';
  document.body.classList.add('blinq-home');
  window.calls=[];window.tt=false;
  const sub={endpoint:'https://fcm.googleapis.com/x',toJSON(){return {endpoint:this.endpoint}},unsubscribe:async()=>true};
  const reg={pushManager:{getSubscription:async()=>sub,subscribe:async()=>sub}};
  Object.defineProperty(navigator,'serviceWorker',{configurable:true,value:{getRegistration:async()=>reg,register:async()=>reg,ready:Promise.resolve(reg),addEventListener(){}}});
  window.PushManager=window.PushManager||function(){};
  window.Notification={permission:'granted',requestPermission:async()=>'granted'};
  BlinqAuth.pushConfig=async()=>({enabled:true,eligible:true,public_key:'AAAA',tt_notifications_ready:true,match_reminders:{ready:false}});
  BlinqAuth.pushPreferences=async()=>({tt:window.tt,match_reminders:false,lead_minutes:15});
  BlinqAuth.pushSubscribe=async(s,o)=>{calls.push(['on',o.channel]);window.tt=true;};
  BlinqAuth.pushUnsubscribe=async(e,c)=>{calls.push(['off',c]);window.tt=false;};
  window.board=n=>({items:Array.from({length:n},(_,i)=>({players:['Adam Novák '+i,'Karol Malý'],side:0,rank:i+1,
    start:new Date(Date.now()+3600000*(i+1)).toISOString(),observed:new Date().toISOString(),book:'Niké SK',price:1.7,probability:.66,score:null,added:i>0}))});
  BlinqAuth.ttBoard=async()=>board(3);BlinqAuth.ttResults=async()=>({day:new Date().toISOString().slice(0,10),items:[]});}"""


ACCOUNT = """([plan,status,own])=>{const s=countTest.state;Object.assign(s.feed.account,{plan,status});
  own===null?localStorage.removeItem('blinq.panel.hidden'):localStorage.setItem('blinq.panel.hidden',JSON.stringify(own));
  document.querySelector('#insightShortcut').hidden=false;document.querySelector('#insightBell').hidden=false;countTest.refreshTopPlanCta();}"""
ICONS = dict(live='#insightShortcut', upgrade='#topUpgradeButton', tt='#ttNotifyButton', info='#insightBell')


def check_panel(page, width, tt_icon):
    """Phone icons: level default, order, lock and the user's own choice. Desktop always shows all."""
    panel = page.locator('#accountDialog [data-panel-settings]')
    phone = width < 760

    def shown():
        found = [(page.locator(css).bounding_box()['x'], name) for name, css in ICONS.items() if page.locator(css).is_visible()]
        return [name for _, name in sorted(found)]

    def dialog(is_open):
        page.evaluate("open=>open?document.querySelector('#profileAccountLink').click():document.querySelector('#accountDialog').close()", is_open)

    page.evaluate("""()=>{countTest.state.ui.dashboard.mobile_panel={
      elite:{order:['info','tt','upgrade','live'],hidden:['live','upgrade'],locked:['live','tt']},
      rookie:{order:['live','upgrade','tt','info'],hidden:['upgrade','info'],locked:[]}};}""")
    page.evaluate(ACCOUNT, ['elite', 'active', None])
    if not phone:
        page.evaluate(ACCOUNT, ['elite', 'active', ['tt', 'live', 'upgrade', 'info']])
        assert tt_icon.is_visible() and shown() == ['live', 'upgrade', 'info'], shown()  # TT sits in the navigation
        for admin in (False, True):
            page.evaluate("on=>document.body.classList.toggle('blinq-admin',on)", admin)
            dialog(True)
            assert not panel.is_visible()
            dialog(False)
        page.evaluate("document.body.classList.remove('blinq-admin')")
        return
    assert shown() == ['info', 'tt'], shown()
    dialog(True)
    assert panel.locator('[data-panel-item]').evaluate_all("n=>n.map(x=>[x.dataset.panelItem,x.checked,x.disabled])") == [
        ['info', True, False], ['tt', True, True], ['upgrade', False, False], ['live', False, True]]
    if os.getenv('BLINQ_SHOTS'):
        panel.scroll_into_view_if_needed()
        page.screenshot(path=f"{os.environ['BLINQ_SHOTS']}/panel-{width}.png")
    panel.locator('[data-panel-item=upgrade]').check()
    dialog(False)
    assert shown() == ['info', 'tt', 'upgrade'], shown()  # everything on is the user's own choice, the lock still holds
    assert page.evaluate("localStorage.getItem('blinq.panel.hidden')") == '[]'
    page.evaluate(ACCOUNT, ['elite', 'active', ['tt', 'info']])
    assert shown() == ['tt', 'upgrade'], shown()
    page.locator('.header-top .brand').click()
    menu = page.locator('dialog[open]').inner_text()
    assert 'Stolný tenis' in menu and 'Výsledky' in menu and 'Porovnávač' in menu, menu
    page.keyboard.press('Escape')
    # Upgrade stays on Bronze and expired accounts whatever Admin or the device says.
    for plan, status in (('rookie', 'active'), ('rookie', 'trial'), ('elite', 'expired')):
        for own in (None, ['upgrade']):
            page.evaluate(ACCOUNT, [plan, status, own])
            assert 'upgrade' in shown(), (plan, status, own)
        dialog(True)
        assert panel.locator('[data-panel-item=upgrade]').count() == 0
        dialog(False)
    page.evaluate(ACCOUNT, ['pro', 'active', ['upgrade']])
    assert shown() == ['live', 'tt', 'info'], shown()


def check_admin(browser, width):
    page = browser.new_page(viewport=dict(width=width, height=950))
    page.route("**/*", route_request)
    page.goto(ORIGIN + "/index.html?lang=sk", wait_until="networkidle")
    page.evaluate(MOCK)
    page.evaluate(SCENARIO, 'elite')
    page.evaluate("""()=>{const h=countTest,s=h.state;s.feed.account={role:'admin',is_admin:true,plan:'admin',status:'active',email:'a@b.c'};
      delete s.ui.dashboard.mobile_panel;s.route='admin';s.adminTab='panel';document.body.classList.add('blinq-admin');
      const host=document.querySelector('#routePanel');host.hidden=false;host.innerHTML=h.renderAdminRoute();h.wireAdmin();}""")
    rows = page.locator('[data-admin-panel-row]')
    icons = lambda: page.locator('[data-admin-panel-icon]').evaluate_all("n=>n.map(x=>x.dataset.adminPanelIcon+(x.querySelector('.admin-panel-padlock')?'*':''))")

    def level(plan):
        page.locator(f'[data-admin-plan-chip={plan}]').click()
        assert rows.evaluate_all("n=>n.map(x=>x.dataset.adminPanelRow)") == [plan]

    # The preview follows the access rules of the real header; * is an icon with a padlock.
    page.evaluate("""()=>{const u=countTest.state.ui;u.notifications={enabled:true,live_min_level:'legend'};
      u.dashboard.tt_hub={...u.dashboard.tt_hub,access:{rookie:false}};u.dashboard.handball_hub={...u.dashboard.handball_hub,enabled:false};}""")
    for plan, expected in dict(expired=['upgrade', 'tt*'], rookie=['live*', 'upgrade', 'tt*', 'info'], pro=['live*', 'upgrade', 'tt', 'info'],
                               legend=['live', 'upgrade', 'tt', 'info'], goat=['live', 'tt', 'info']).items():
        level(plan)
        assert icons() == expected, (plan, icons())
    page.evaluate("countTest.state.ui.dashboard.handball_hub.enabled=true")
    cell = lambda plan, kind, icon: page.locator(f'[data-admin-panel={kind}][data-admin-panel-id={icon}][data-admin-panel-plan={plan}]')
    for plan in ('expired', 'rookie'):
        level(plan)
        for kind in ('show', 'lock'):
            assert cell(plan, kind, 'upgrade').is_disabled() and cell(plan, kind, 'upgrade').is_checked()
    level('elite')
    assert icons() == ['live*', 'upgrade', 'tt', 'hb', 'info'], icons()
    cell('elite', 'show', 'live').uncheck()
    cell('elite', 'lock', 'live').check()
    cell('elite', 'left', 'tt').click()
    assert cell('elite', 'right', 'info').is_disabled()
    assert page.evaluate("countTest.state.ui.dashboard.mobile_panel") == {
        'elite': {'order': ['live', 'tt', 'upgrade', 'hb', 'info'], 'hidden': ['live'], 'locked': ['live']}}
    assert icons() == ['tt', 'upgrade', 'hb', 'info'], icons()
    if os.getenv('BLINQ_SHOTS'):
        page.screenshot(path=f"{os.environ['BLINQ_SHOTS']}/admin-elite-{width}.png", full_page=True)
    level('rookie')
    cell('rookie', 'show', 'info').uncheck()
    from tbt.services.admin_storage import validate_mobile_panel
    validate_mobile_panel(page.evaluate("countTest.state.ui.dashboard.mobile_panel"))
    assert page.evaluate('document.documentElement.scrollWidth<=innerWidth+1')
    if os.getenv('BLINQ_SHOTS'):
        page.screenshot(path=f"{os.environ['BLINQ_SHOTS']}/admin-{width}.png", full_page=True)
    page.close()
    print('PASS admin', width)


def main():
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True, executable_path=browser_path())
        for width in (390, 1440):
            page = browser.new_page(viewport=dict(width=width, height=950))
            page.route("**/*", route_request)
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.goto(ORIGIN + "/index.html?lang=sk", wait_until="networkidle")
            page.evaluate(MOCK)
            page.evaluate(SCENARIO, 'elite')
            page.evaluate("countTest.state.feed.account.email='test@example.com'")
            icon = page.locator('#ttNotifyButton' if width < 760 else '#ttNavLink')
            badge = icon.locator('[data-tt-count]')
            assert icon.is_visible() and not badge.is_visible()
            if width > 760:
                order = page.evaluate("[...document.querySelector('.reference-navigation').children].map(n=>n.id||n.dataset.route)")
                assert order[:4] == ['predictions', 'ttNavLink', 'hbNavLink', 'results'], order
            page.evaluate("document.querySelector('#profileAccountLink').click()")
            assert page.locator('#accountDialogTitle').inner_text() == 'Profil a nastavenia'
            toggle = page.locator('#accountDialog [data-tt-notify-toggle]')
            page.wait_for_function("!document.querySelector('#accountDialog [data-tt-notify-toggle]').disabled")
            toggle.check()
            page.wait_for_function("window.tt===true")
            # One pick is already known, two added ones and a result are news.
            page.evaluate("""async()=>{const b=board(3);b.items[0].score=[3,1];BlinqAuth.ttBoard=async()=>b;
              const k=b.items[0];localStorage.setItem('blinq.tt.seen',JSON.stringify([k.start+'|'+k.players.join('|')]));}""")
            page.evaluate("document.dispatchEvent(new Event('visibilitychange'))")
            folder = os.getenv('BLINQ_SHOTS')
            if folder:
                page.locator('#accountDialog [data-tt-notify]').scroll_into_view_if_needed()
                page.screenshot(path=f'{folder}/settings-{width}.png')
            page.evaluate("document.querySelector('#accountDialog').close()")
            page.wait_for_function("[...document.querySelectorAll('[data-tt-count]')].every(b=>b.textContent==='3'&&!b.hidden)")
            assert icon.is_visible()
            assert page.evaluate('document.documentElement.scrollWidth<=innerWidth+1')
            box = icon.bounding_box()
            assert box['x'] >= 0 and box['x'] + box['width'] <= width
            if folder:
                page.screenshot(path=f'{folder}/icon-{width}.png', clip=dict(x=0, y=0, width=width, height=90))
            icon.click()
            page.wait_for_selector('[data-tt-rank="3"]')
            assert page.url.endswith('#tt')
            assert not badge.is_visible()
            if width > 760:
                assert page.evaluate("[...document.querySelectorAll('.reference-navigation .active')].map(n=>n.id)") == ['ttNavLink']
                page.locator('.reference-navigation [data-route=predictions]').click()
                assert page.evaluate("[...document.querySelectorAll('.reference-navigation .active')].map(n=>n.dataset.route)") == ['predictions']
            page.evaluate("document.querySelector('#profileAccountLink').click()")
            page.wait_for_function("document.querySelector('#accountDialog [data-tt-notify-toggle]').checked")
            toggle.uncheck()
            page.wait_for_function("window.tt===false")
            page.evaluate("document.querySelector('#accountDialog').close()")
            check_panel(page, width, icon)
            assert page.evaluate('calls') == [['on', 'tt'], ['off', 'tt']]
            assert not errors, errors
            page.close()
            print('PASS', width)
            check_admin(browser, width)


if __name__ == '__main__':
    main()
