"""TT notices: settings switch, header icon, badge and return to off. No live credentials or sends."""
import os
from urllib.parse import urlparse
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
  Object.keys(localStorage).filter(k=>k.startsWith('blinq.panel')).forEach(k=>localStorage.removeItem(k));
  s.feed.account.id='u-'+(window.panelUser=(window.panelUser||0)+1);
  window.saved={version:1,revision:own?1:0,reset:!own,order:own?own.order:[],hidden:own?own.hidden:[]};
  BlinqAuth.updateNavigationPreferences=async p=>{if(window.offline)throw new Error('offline');
    window.saved={version:1,revision:p.expected_revision+1,reset:p.reset,order:p.order,hidden:p.hidden};
    return {id:s.feed.account.id,navigation_preferences:saved};};
  s.feed.account.navigation_preferences=saved;countPanel.panelHydrateAccount(s.feed.account);
  document.querySelector('#insightShortcut').hidden=false;document.querySelector('#insightBell').hidden=false;countTest.refreshTopPlanCta();}"""
PHONE = ['tennis', 'live', 'upgrade', 'tt', 'info', 'results', 'bracket', 'compare']
DESKTOP = ['tennis', 'tt', 'results', 'bracket', 'compare', 'live', 'upgrade', 'info']


def panel_route(route):
    """The shared fixture plus the one function the account response calls."""
    if urlparse(route.request.url).path != '/app.js':
        return route_request(route)
    hook = '  window.countPanel={showStatus,statusText,panelHydrateAccount,paintTTLock,paintHB,renderInsightBell,setRoute,settledPublishedEntries,todayPublishedPickCount,selectedResultsMembership,memo:()=>resultsRouteMemo};\n  boot();'
    real = route.fulfill

    class Hooked:
        request = route.request

        @staticmethod
        def fulfill(**kw):
            body = kw['body'].replace('  boot();', hook)
            assert hook in body
            real(**{**kw, 'body': body})
    route_request(Hooked)


def check_panel(page, width):
    """One icon strip: Admin's level default and lock, then the member's own icons and order kept with the account."""
    panel = page.locator('#accountDialog [data-panel-settings]')
    nodes = dict(tennis='[data-route=predictions]', results='[data-route=results]', bracket='[data-route=bracket]',
                 compare='[data-route=compare]', live='#insightShortcut', upgrade='#topUpgradeButton', tt='#ttNavLink',
                 hb='#hbNavLink', info='#insightBell', projects='#bqm-projects')

    def shown():
        return page.evaluate("""nodes=>{const rail=document.querySelector('#headerIconRail');
          return Object.entries(nodes).map(([id,css])=>[id,rail.querySelector(css)]).filter(([,n])=>n&&n.getClientRects().length)
            .sort((a,b)=>a[1].getBoundingClientRect().x-b[1].getBoundingClientRect().x).map(([id])=>id)}""", nodes)

    def dialog(is_open):
        page.evaluate("open=>open?(document.querySelector('#profileAccountLink').click(),document.querySelector('#accountTab-icons').click()):document.querySelector('#accountDialog').close()", is_open)

    def fixed_rows(expected):
        """Exactly these rows are grey: no checkbox, arrow or dragging works; every other row stays editable."""
        rows = panel.locator('[data-panel-option]').evaluate_all("""n=>n.map(x=>[x.dataset.panelOption,x.classList.contains('is-fixed'),
          [...x.querySelectorAll('input,button')].every(b=>b.disabled),x.querySelector('input').disabled,x.draggable])""")
        assert sorted(r[0] for r in rows if r[1]) == sorted(expected), rows
        assert all(r[2] and not r[4] if r[1] else not r[3] and r[4] for r in rows), rows

    def synced():
        page.wait_for_function("document.querySelector('#accountDialog [data-panel-status]').textContent==='Uložené a synchronizované'")

    page.evaluate("()=>{const d=countTest.state.ui.dashboard;delete d.mobile_panel;d.comparator={...d.comparator,plans:{...d.comparator?.plans,elite:true}};}")
    page.evaluate(ACCOUNT, ['elite', 'active', None])
    assert shown() == (PHONE if width < 760 else DESKTOP), shown()
    # The member hides one icon and moves another; both reach the account and survive on another device.
    dialog(True)
    rows = panel.locator('[data-panel-option]').evaluate_all("n=>n.map(x=>x.dataset.panelOption)")
    assert rows == shown(), rows
    if os.getenv('BLINQ_SHOTS'):
        panel.scroll_into_view_if_needed()
        page.screenshot(path=f"{os.environ['BLINQ_SHOTS']}/panel-{width}.png")
    panel.locator('[data-panel-item=bracket]').uncheck()
    synced()
    panel.locator('[data-panel-id=info][data-panel-move="-1"]').click()
    synced()
    expected = [x for x in rows if x != 'bracket']
    at = expected.index('info')
    expected[at - 1], expected[at] = expected[at], expected[at - 1]
    assert shown() == expected, (shown(), expected)
    own = page.evaluate('({order:saved.order,hidden:saved.hidden})')
    assert own['hidden'] == ['bracket'], own
    page.evaluate(ACCOUNT, ['elite', 'active', own])
    assert shown() == expected, shown()
    # The arrow onto a bar sends an icon straight to the end; the last one has nowhere to go.
    first = expected[0]
    panel.locator(f'[data-panel-id={first}][data-panel-move=end]').click()
    synced()
    expected = expected[1:] + [first]
    assert shown() == expected, (shown(), expected)
    assert panel.locator(f'[data-panel-id={first}][data-panel-move=end]').is_disabled()
    assert panel.locator('[data-panel-move]').evaluate_all('n=>n.every(x=>{const r=x.getBoundingClientRect();return r.width>=40&&r.height>=44})')
    # The name never runs under the arrows on a narrow phone, and the switch stays behind them.
    if width < 760:
        for narrow in (360, width):
            page.set_viewport_size(dict(width=narrow, height=950))
            assert panel.locator('[data-panel-option]').evaluate_all("""n=>n.every(x=>{const r=document.createRange(),name=[...x.querySelector('label').childNodes].filter(c=>c.nodeType===3&&c.data.trim()).pop();r.selectNodeContents(name);
                const buttons=[...x.querySelectorAll('button')].map(b=>b.getBoundingClientRect()),row=x.getBoundingClientRect(),toggle=x.querySelector('input').getBoundingClientRect();
                return r.getBoundingClientRect().width>0&&r.getBoundingClientRect().right<=buttons[0].left&&buttons.at(-1).right<=toggle.left&&toggle.right<=row.right+1;})"""), narrow
            if os.getenv('BLINQ_SHOTS'):
                panel.screenshot(path=f"{os.environ['BLINQ_SHOTS']}/end-{narrow}.png")
    # Without a connection the choice still works here and says so.
    dialog(False)
    dialog(True)
    page.evaluate('window.offline=true')
    panel.locator('[data-panel-item=results]').uncheck()
    page.wait_for_function("document.querySelector('#accountDialog [data-panel-status]').textContent.includes('synchronizácia zlyhala')")
    assert 'results' not in shown()
    page.evaluate('window.offline=false')
    panel.locator('[data-panel-reset]').click()
    synced()
    assert shown() == rows and page.evaluate('saved.reset'), shown()
    dialog(False)
    page.locator('.header-top .brand').click()
    menu = page.locator('dialog[open]').inner_text()
    assert 'Stolný tenis' in menu and 'Výsledky' in menu and 'Porovnávač' in menu, menu
    page.keyboard.press('Escape')
    # Admin's default and lock still hold, also against an older own choice.
    page.evaluate("""()=>{countTest.state.ui.dashboard.mobile_panel={
      elite:{order:['info','tt','upgrade','live'],hidden:['live','upgrade'],locked:['live','tt']}};}""")
    page.evaluate(ACCOUNT, ['elite', 'active', None])
    assert 'live' not in shown() and 'upgrade' not in shown() and shown()[:3] == ['tennis', 'info', 'tt'], shown()  # phone and desktop
    dialog(True)
    # A locked icon looks normal in the header; its row in the profile is grey, without a padlock.
    fixed_rows(['live', 'tt'])
    assert panel.locator('[data-panel-item=tt]').is_checked() and not panel.locator('[data-panel-item=live]').is_checked() and '🔒' not in panel.inner_text()
    assert page.locator('#ttNavLink .comparator-access-lock').is_hidden()
    dialog(False)
    page.evaluate(ACCOUNT, ['elite', 'active', dict(order=[], hidden=['tt', 'info'])])
    assert 'tt' in shown() and 'info' not in shown() and 'live' not in shown(), shown()
    for status in ('trial', 'expired'):
        page.evaluate(ACCOUNT, ['elite', status, None])
        assert 'tt' in shown(), (status, shown())  # shown by Admin: a padlocked offer, no access
    # Without access a shown TT stays with its padlock, without Admin's lock; the member may still hide it.
    page.evaluate("()=>{delete countTest.state.ui.dashboard.mobile_panel}")
    page.evaluate(ACCOUNT, ['elite', 'active', dict(order=[], hidden=['info'])])
    tt = "on=>{const d=countTest.state.ui.dashboard;d.tt_hub={...d.tt_hub,access:{...d.tt_hub?.access,elite:on}};countTest.refreshTopPlanCta();}"
    page.evaluate(tt, False)
    assert 'tt' in shown() and 'info' not in shown(), shown()
    dialog(True)
    assert panel.locator('[data-panel-item=tt]').is_enabled() and panel.locator('[data-panel-item=info]').count() == 1
    dialog(False)
    # The published Silver set-up: Comparator, draw and Live are shown, not locked, without access. Each keeps a padlock and offers the upgrade.
    silver = '''on=>{const u=countTest.state.ui,d=u.dashboard;d.mobile_panel={elite:{order:['tennis','tt','hb','results','projects','bracket','compare','live','upgrade','info'],hidden:['projects'],locked:['upgrade','info']}};
      window.before=window.before||structuredClone([d.comparator,d.bracket_page,u.notifications]);
      if(on){d.comparator={...d.comparator,plans:{...d.comparator?.plans,elite:false,legend:true,goat:true}};d.bracket_page={...d.bracket_page,plans:{...d.bracket_page?.plans,elite:false,legend:true,goat:true}};
        u.notifications={...u.notifications,enabled:true,live_min_level:'legend'};}
      else{[d.comparator,d.bracket_page,u.notifications]=window.before;delete d.mobile_panel;}
      countTest.refreshTopPlanCta();}'''
    page.evaluate(ACCOUNT, ['elite', 'active', None])
    page.evaluate(silver, True)
    page.evaluate("()=>{countPanel.renderInsightBell();countPanel.setRoute('predictions',false)}")
    for icon in ('compare', 'bracket', 'live'):
        assert icon in shown(), (icon, shown())
        node = page.locator('#headerIconRail ' + nodes[icon])
        assert node.locator('.comparator-access-lock').is_visible() or icon == 'live', icon
        url = page.url
        node.click()
        assert page.locator('#accessHint').is_visible() and page.url == url, icon
        page.locator('#accessHintClose').click()
    page.evaluate(silver, False)
    page.evaluate("()=>{countPanel.renderInsightBell();countPanel.setRoute('predictions',false)}")
    page.evaluate(ACCOUNT, ['elite', 'active', dict(order=[], hidden=['info'])])
    page.evaluate(tt, False)
    # Hidden by Admin: no icon. Shown and locked: the icon has its padlock and offers the upgrade; its row is grey.
    lock = "([hidden,locked])=>{countTest.state.ui.dashboard.mobile_panel={elite:{order:['live','upgrade','tt','hb','info'],hidden,locked}};countTest.refreshTopPlanCta();}"
    page.evaluate(lock, [['tt'], ['tt']])
    assert 'tt' not in shown(), shown()
    page.evaluate(lock, [[], ['tt']])
    assert 'tt' in shown(), shown()
    page.evaluate("countPanel.paintTTLock()")
    page.wait_for_function("document.querySelector('#ttNavLink').classList.contains('is-tt-locked')")
    assert page.locator('#ttNavLink .comparator-access-lock').is_visible()
    url = page.url
    page.locator('#ttNavLink').click()
    assert page.locator('#accessHint').is_visible(), page.locator('#accessHint').inner_text()
    assert page.url == url
    page.evaluate("document.querySelector('#accessHint').hidden=true")
    # Every icon locked: all rows stay grey and there is nothing to restore.
    dialog(True)
    fixed_rows(['tt'])
    dialog(False)
    page.evaluate(lock.replace("['live','upgrade','tt','hb','info']", "['tennis','live','upgrade','tt','hb','info','projects','results','bracket','compare']"),
                  [[], ['tennis', 'live', 'upgrade', 'tt', 'hb', 'info', 'projects', 'results', 'bracket', 'compare']])
    dialog(True)
    fixed_rows(panel.locator('[data-panel-item]').evaluate_all('n=>n.map(x=>x.dataset.panelItem)'))
    assert panel.is_visible() and panel.locator('[data-panel-reset]').count() == 0
    dialog(False)
    page.evaluate("()=>{delete countTest.state.ui.dashboard.mobile_panel}")
    page.evaluate(tt, True)
    page.evaluate("countPanel.paintTTLock()")
    assert 'tt' in shown() and 'info' not in shown(), shown()
    # Until Admin sets the level, Upgrade stays on Bronze and expired accounts whatever the member chose earlier.
    for plan, status in (('rookie', 'active'), ('rookie', 'trial'), ('elite', 'expired')):
        page.evaluate(ACCOUNT, [plan, status, dict(order=[], hidden=['upgrade'])])
        assert 'upgrade' in shown(), (plan, status)
        dialog(True)
        fixed_rows(['upgrade'])
        if os.getenv('BLINQ_SHOTS') and status == 'active':
            panel.scroll_into_view_if_needed()
            panel.screenshot(path=f"{os.environ['BLINQ_SHOTS']}/panel-bronze-{width}.png")
        dialog(False)
    page.evaluate(ACCOUNT, ['pro', 'active', dict(order=[], hidden=['upgrade'])])
    assert 'upgrade' not in shown(), shown()


ALL = ['tennis', 'live', 'upgrade', 'tt', 'hb', 'info', 'projects', 'results', 'bracket', 'compare']
REST = ALL[-4:]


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
    icons = lambda: page.locator('[data-admin-panel-icon]').evaluate_all("n=>n.map(x=>x.dataset.adminPanelIcon)")

    def level(plan):
        page.locator(f'[data-admin-plan-chip={plan}]').click()
        assert rows.evaluate_all("n=>n.map(x=>x.dataset.adminPanelRow)") == [plan]

    # The preview follows the access rules of the real header.
    page.evaluate("""()=>{const u=countTest.state.ui;u.notifications={enabled:true,live_min_level:'legend'};
      u.dashboard.tt_hub={...u.dashboard.tt_hub,access:{rookie:false}};u.dashboard.handball_hub={...u.dashboard.handball_hub,enabled:false};}""")
    for plan, expected in dict(expired=['upgrade', 'tt'], rookie=['live', 'upgrade', 'tt', 'info'], pro=['live', 'upgrade', 'tt', 'info'],
                               legend=['live', 'upgrade', 'tt', 'info'], goat=['live', 'tt', 'info']).items():
        level(plan)
        # Every level lists all ten icons; the ones after the quick icons follow the access rules too.
        assert page.locator('[data-admin-panel-item]').evaluate_all("n=>n.map(x=>x.dataset.adminPanelItem)") == ALL, plan
        assert icons()[0] == 'tennis' and [x for x in icons()[1:] if x not in REST] == expected, (plan, icons())
    page.evaluate("countTest.state.ui.dashboard.handball_hub.enabled=true")
    cell = lambda plan, kind, icon: page.locator(f'[data-admin-panel={kind}][data-admin-panel-id={icon}][data-admin-panel-plan={plan}]')
    for plan in ('expired', 'rookie'):
        level(plan)
        for kind in ('show', 'lock'):
            assert cell(plan, kind, 'upgrade').is_enabled() and cell(plan, kind, 'upgrade').is_checked()
        assert page.locator('[data-admin-panel-item] input:disabled').count() == 0
    level('elite')
    assert icons()[1:6] == ['live', 'upgrade', 'tt', 'hb', 'info'], icons()
    # Zobraziť shows the icon; access, set in Prístupy (Live in INFO & LIVE), only decides about the padlock.
    note = lambda icon: page.locator(f'[data-admin-panel-item={icon}] small').inner_text()
    assert note('live') == 'So zámkom, ponúka upgrade. Prístup zapneš v INFO & LIVE' and note('tt') == 'Prístup zapnutý v karte Prístupy', (note('live'), note('tt'))
    for on in (False, True):
        page.evaluate("on=>{const d=countTest.state.ui.dashboard;d.comparator={...d.comparator,plans:{...d.comparator?.plans,elite:on}};}", on)
        level('elite')
        assert 'compare' in icons() and note('compare') == ('Prístup zapnutý v karte Prístupy' if on else 'So zámkom, ponúka upgrade. Prístup zapneš v karte Prístupy'), (on, icons())
        assert page.locator('[data-admin-panel-icon=compare] .admin-panel-padlock').count() == (not on)
    cell('elite', 'lock', 'live').check()
    assert icons()[:2] == ['tennis', 'live'] and page.locator('[data-admin-panel-icon=live] .admin-panel-padlock').is_visible() and note('live').startswith('So zámkom, ponúka upgrade')
    cell('elite', 'show', 'live').uncheck()
    # Results hidden for the level stay hidden in the header, so the preview shows no padlock either.
    page.evaluate("()=>{const x=countTest.state.ui.elements.SIDEBAR_RESULTS.access;window.was=x.elite;x.elite='hidden';}")
    cell('elite', 'lock', 'results').check()
    assert 'results' not in icons() and note('results') == 'Nezobrazí sa: Výsledky sú pre level skryté', note('results')
    page.evaluate("()=>{countTest.state.ui.elements.SIDEBAR_RESULTS.access.elite=window.was;}")
    cell('elite', 'lock', 'results').uncheck()
    cell('elite', 'left', 'tt').click()
    assert page.evaluate("document.activeElement.dataset.adminPanel+document.activeElement.dataset.adminPanelId") == 'lefttt'
    for box in page.locator('[data-admin-panel-item] .admin-panel-move button').evaluate_all('n=>n.map(x=>{const r=x.getBoundingClientRect();return [r.width,r.height]})'):
        assert min(box) >= 44, box
    assert cell('elite', 'left', 'tennis').is_disabled() and cell('elite', 'right', 'compare').is_disabled()
    assert page.evaluate("countTest.state.ui.dashboard.mobile_panel") == {
        'elite': {'order': ['tennis', 'live', 'tt', 'upgrade', 'hb', 'info'] + REST, 'hidden': ['live'], 'locked': ['live']}}
    assert icons() == ['tennis', 'tt', 'upgrade', 'hb', 'info'] + REST, icons()
    assert cell('elite', 'end', 'compare').is_disabled()
    before = page.evaluate("structuredClone(countTest.state.ui.dashboard.mobile_panel)")
    cell('elite', 'end', 'tt').click()
    assert page.evaluate("countTest.state.ui.dashboard.mobile_panel.elite.order") == [x for x in before['elite']['order'] if x != 'tt'] + ['tt']
    page.evaluate("was=>{countTest.state.ui.dashboard.mobile_panel=was;}", before)
    level('elite')
    if os.getenv('BLINQ_SHOTS'):
        page.screenshot(path=f"{os.environ['BLINQ_SHOTS']}/admin-elite-{width}.png", full_page=True)
    level('rookie')
    cell('rookie', 'show', 'info').uncheck()
    # Nothing is fixed for Admin: Upgrade on Bronze can be hidden and unlocked, and back.
    cell('rookie', 'show', 'upgrade').uncheck()
    cell('rookie', 'lock', 'upgrade').uncheck()
    assert 'upgrade' not in icons() and page.evaluate("(({hidden,locked})=>[hidden,locked])(countTest.state.ui.dashboard.mobile_panel.rookie)") == [['upgrade', 'info'], []]
    from tbt.services.admin_storage import validate_mobile_panel
    validate_mobile_panel(page.evaluate("countTest.state.ui.dashboard.mobile_panel"))
    assert page.evaluate('document.documentElement.scrollWidth<=innerWidth+1')
    if os.getenv('BLINQ_SHOTS'):
        page.screenshot(path=f"{os.environ['BLINQ_SHOTS']}/admin-{width}.png", full_page=True)
    page.close()
    print('PASS admin', width)


def check_level_preview(browser, width):
    """Admin opens the whole site as a level: its icons and access, nothing stored, and one click back."""
    page = browser.new_page(viewport=dict(width=width, height=900))
    errors = []
    page.on('pageerror', lambda e: errors.append(str(e)))
    page.route("**/*", panel_route)
    page.goto(ORIGIN + "/index.html?lang=sk", wait_until="networkidle")
    page.evaluate(MOCK)
    page.evaluate(SCENARIO, 'elite')
    page.evaluate(ACCOUNT, ['admin', 'active', dict(order=[], hidden=['bracket', 'tennis'])])
    page.evaluate("""([order])=>{const s=countTest.state,u=s.ui,d=u.dashboard;Object.assign(s.feed.account,{role:'admin',is_admin:true});
      u.notifications={enabled:true,live_min_level:'legend'};d.tt_hub={...d.tt_hub,access:{rookie:false}};
      d.handball_hub={...d.handball_hub,enabled:true,access:{rookie:false}};d.comparator={...d.comparator,plans:{pro:true,elite:true,legend:true,goat:true}};
      u.elements.SIDEBAR_RESULTS.access={...u.elements.SIDEBAR_RESULTS.access,expired:'locked',rookie:'locked',elite:'active',goat:'active'};
      d.mobile_panel={rookie:{order,hidden:['info'],locked:['upgrade','live']},expired:{order,hidden:order.filter(x=>x!=='upgrade'),locked:['upgrade']}};
      s.adminTab='panel';s.adminPlan='rookie';BlinqAuth.handballBoard=async()=>board(2);
      window.writes=0;const save=BlinqAuth.updateNavigationPreferences;BlinqAuth.updateNavigationPreferences=p=>{window.writes++;return save(p);};
      countPanel.renderInsightBell();countPanel.paintHB();countPanel.paintTTLock();countPanel.setRoute('admin');}""", [ALL])
    header = lambda: page.evaluate("""()=>{const n={tennis:'[data-route=predictions]',results:'[data-route=results]',bracket:'[data-route=bracket]',compare:'[data-route=compare]',
      live:'#insightShortcut',upgrade:'#topUpgradeButton',tt:'#ttNavLink',hb:'#hbNavLink',info:'#insightBell'},rail=document.querySelector('#headerIconRail');
      return Object.keys(n).filter(id=>rail.querySelector(n[id])?.getClientRects().length).sort()}""")
    own = header()
    assert 'bracket' not in own and 'tennis' not in own, own
    bar, button = page.locator('#levelPreviewBar'), page.locator('[data-admin-action=preview]')
    for tab in ('layout', 'panel'):
        page.evaluate("tab=>{countTest.state.adminTab=tab;countPanel.setRoute('admin');}", tab)
        assert button.count() == 1 and button.is_visible() and bar.count() == 0, tab
    for plan in ('expired', 'rookie', 'elite', 'goat'):
        page.locator(f'[data-admin-plan-chip={plan}]').click()
        expected = sorted(x for x in page.locator('[data-admin-panel-icon]').evaluate_all("n=>n.map(x=>x.dataset.adminPanelIcon)") if x != 'projects')
        button.click()
        assert bar.is_visible() and bar.locator('select').input_value() == plan and page.evaluate("countTest.state.route") == 'predictions'
        assert header() == expected, (width, plan, header(), expected)
        assert page.evaluate('document.documentElement.scrollWidth<=innerWidth+1'), (width, plan)
        box = bar.bounding_box()
        assert box['x'] >= 0 and box['x'] + box['width'] <= width, box
        nav = page.evaluate("(()=>{const n=document.querySelector('#mobileTabs'),r=n.getBoundingClientRect();return r.height&&getComputedStyle(n).position==='fixed'?r.top:innerHeight})()")
        assert box['y'] + box['height'] <= nav, (width, box, nav)
        if os.getenv('BLINQ_SHOTS'):
            page.wait_for_timeout(300)
            page.screenshot(path=f"{os.environ['BLINQ_SHOTS']}/view-as-{plan}-{width}.png")
        bar.locator('button').click()
        assert bar.count() == 0 and page.evaluate("countTest.state.route+countTest.state.adminPlan") == 'admin' + plan
        assert header() == own, (width, plan, header(), own)
    # The bar switches the level in place; the profile shows the level's rows and stores nothing.
    page.locator('[data-admin-plan-chip=goat]').click()
    button.click()
    bar.locator('select').select_option('rookie')
    assert page.evaluate("countTest.state.previewPlan") == 'rookie' and page.locator('#ttNavLink .comparator-access-lock').is_visible()
    # A sport open in one level closes when the next level has no access to it.
    for plan in ('expired', 'rookie'):
        for sport in ('tt', 'handball', 'resultstt', 'resultshandball'):
            bar.locator('select').select_option('goat')
            page.evaluate("r=>{history.pushState(null,'','#'+r);countPanel.setRoute(r,false);}", sport)
            assert page.url.endswith('#' + sport), (plan, sport, page.url, page.evaluate('[countTest.state.previewPlan,countTest.state.route,JSON.stringify(countTest.state.ui.dashboard.tt_hub.access),JSON.stringify(countTest.state.ui.dashboard.handball_hub.access),JSON.stringify(countTest.state.ui.elements.SIDEBAR_RESULTS.access)]'))
            bar.locator('select').select_option('elite')
            assert page.url.endswith('#' + sport), page.url
            bar.locator('select').select_option(plan)
            assert page.url.endswith('#predictions') and page.locator('#ttNavLink .comparator-access-lock').is_visible() == (plan == 'rookie'), (plan, sport, page.url)
    # Results rendered for one level are not reused for the next.
    page.evaluate("()=>{const f=countTest.state.feed;f.results_snapshot='s1';f.results=f.results||[];history.pushState(null,'','#results');}")
    bar.locator('select').select_option('goat')
    page.evaluate("countPanel.setRoute('results')")
    page.evaluate("()=>{const m=countPanel.memo();if(!m)throw new Error('results are not cached here');m.html='<p data-old>old level</p>'+m.html;}")
    bar.locator('select').select_option('elite')
    assert page.evaluate("countTest.state.route") == 'results' and page.locator('#routePanel [data-old]').count() == 0
    bar.locator('select').select_option('rookie')
    # Today's settled count and total come from the same picks of the level: never more settled than published.
    counts = page.evaluate('''()=>{const s=countTest.state,now=new Date(),row=i=>({event_id:'s'+i,scheduled_at:now.toISOString(),status:'finished',player1:{id:'a'+i,name:'A'+i},player2:{id:'b'+i,name:'B'+i},winner_id:'a'+i,
        market_publications:[{market:'match_winner',section:'top_daily',selection_id:'a'+i,pick:'A'+i,publication_status:'published',issued_at:now.toISOString(),offer_position:i+1,offer_date:now.toISOString(),result:{outcome:'win',status:'win',correct:true}}]});
      const old=[s.feed.results,s.feed.daily_picks,s.feed.member_result_rules];s.feed.results=[0,1,2].map(row);s.feed.daily_picks=[0,1,2].map(row);
      const rule=n=>({daily:{enabled:true,display_state:'active',visible_picks:n,row_overrides:{}}});s.feed.member_result_rules={rookie:rule(1),goat:rule('ALL')};
      const f={category:'all',window:'today',bettingDay:true},out={};for(const [p,n] of [['rookie',1],['goat','ALL']]){const x=s.ui.dashboard.daily_hub.tabs.daily.plans;x[p]={...x[p],display_state:'active',tab_enabled:true,visible_rows:n,row_overrides:{}};}
      for(const plan of ['rookie','goat']){s.previewPlan=plan;out[plan]=[countPanel.settledPublishedEntries(s.feed.results,'all',f).length,countPanel.todayPublishedPickCount()];}
      // An unpublished higher allowance counts as the preview shows it.
      const hub=s.ui.dashboard.daily_hub,had=hub.tabs.daily.plans.rookie;hub.tabs.daily.plans.rookie={...had,display_state:'active',tab_enabled:true,visible_rows:3,row_overrides:{}};
      s.previewPlan='rookie';out.draft=[countPanel.settledPublishedEntries(s.feed.results,'all',f).length,countPanel.todayPublishedPickCount()];hub.tabs.daily.plans.rookie=had;
      // Table tennis and handball Results use the level's rule as well.
      out.scope=['tt','hb'].map(()=>countPanel.selectedResultsMembership({membership:''}));
      s.previewPlan='rookie';[s.feed.results,s.feed.daily_picks,s.feed.member_result_rules]=old;return out;}''')
    assert counts == {'rookie': [1, 1], 'goat': [3, 3], 'draft': [3, 3], 'scope': ['rookie', 'rookie']}, counts
    page.evaluate("document.querySelector('#profileAccountLink').click()")
    page.locator('#accountTab-icons').click()
    row = page.locator('#accountDialog [data-panel-option=upgrade]')
    assert 'is-fixed' in row.get_attribute('class')
    page.locator('#accountDialog [data-panel-item=tennis]').click()
    assert 'neukladajú' in page.locator('#accountDialog [data-panel-status]').inner_text()
    page.evaluate("document.querySelector('#accountDialog').close()")
    bar.locator('button').click()
    assert not page.evaluate("countTest.state.resultsFilters.membership")  # Admin's own Results are not left filtered
    assert page.evaluate('window.writes') == 0 and header() == own and not errors, errors
    page.close()
    print('PASS level preview', width)


def check_notice(page, width):
    """A notice has no full stops, can be closed, and an older timer never hides a newer one."""
    note = page.locator('#statusBanner')
    page.evaluate("countPanel.showStatus('Uložené. Klikni Publikovať.')")
    assert note.locator('[data-status-text]').inner_text() == 'Uložené · Klikni Publikovať'
    assert page.evaluate("['Načítavam...','Platí od 26. 12. 2026.','Hotovo 1.5.','A.'].map(countPanel.statusText)") == ['Načítavam...', 'Platí od 26. 12. 2026', 'Hotovo 1.5', 'A']
    page.evaluate("countPanel.showStatus('Admin koncept bol uložený iba v tomto prehliadači; živý web sa nezmenil.')")
    box = note.bounding_box()
    assert box['x'] >= 0 and box['x'] + box['width'] <= width, box
    if os.getenv('BLINQ_SHOTS'):
        page.screenshot(path=f"{os.environ['BLINQ_SHOTS']}/notice-{width}.png", clip=dict(x=0, y=0, width=width, height=300))
    close = note.get_by_role('button', name='Zavrieť oznámenie')
    size = close.bounding_box()
    assert min(size['width'], size['height']) >= 44, size
    close.click()
    assert not note.is_visible()
    page.evaluate("()=>{countPanel.showStatus('Prvé.');setTimeout(()=>countPanel.showStatus('Druhé.'),3500);}")
    page.wait_for_timeout(6000)
    assert note.is_visible() and note.inner_text().strip() == 'Druhé'
    note.wait_for(state='hidden', timeout=4000)


def check_teaser(browser, width):
    """Zobraziť without access: every such icon has a real padlock, offers the upgrade and opens nothing."""
    page = browser.new_page(viewport=dict(width=width, height=900))
    page.route("**/*", panel_route)
    page.goto(ORIGIN + "/index.html?lang=sk", wait_until="networkidle")
    page.evaluate(MOCK)
    page.evaluate(SCENARIO, 'rookie')
    nodes = dict(live='#insightShortcut', tt='#ttNavLink', hb='#hbNavLink', results='.reference-navigation [data-route=results]',
                 compare='.reference-navigation [data-route=compare]', bracket='.reference-navigation [data-route=bracket]')
    page.evaluate("""([order,locked])=>{const u=countTest.state.ui,d=u.dashboard;u.notifications={enabled:true,live_min_level:'legend'};
      d.tt_hub={...d.tt_hub,access:{rookie:false}};d.handball_hub={...d.handball_hub,enabled:true,access:{rookie:false}};
      d.comparator={...d.comparator,plans:{rookie:false,pro:true}};d.bracket_page={plans:{rookie:false}};u.elements.SIDEBAR_RESULTS.access.rookie='locked';
      const rule={order,hidden:[],locked};d.mobile_panel={rookie:rule,expired:rule};
      window.repaint=()=>{const p=countPanel;p.renderInsightBell();p.paintHB();p.paintTTLock();p.setRoute('predictions');countTest.refreshTopPlanCta();};}""",
                  [ALL, ['upgrade', *nodes]])

    def teaser(icon, css, level):
        node = page.locator(css)
        assert node.is_visible(), (width, icon)
        node.evaluate("n=>n.scrollIntoView({block:'nearest',inline:'center',behavior:'instant'})")
        page.wait_for_timeout(60)
        size = node.evaluate("n=>[...n.querySelectorAll('.comparator-access-lock,.live-access-lock')].map(x=>x.getBoundingClientRect()).map(r=>[r.width,r.height])")
        assert len(size) == 1 and min(size[0]) >= 11, (width, icon, size)
        page.evaluate("document.querySelector('#accessHint').hidden=true")
        url = page.url
        x, y, hit = node.evaluate("""n=>{const r=n.getBoundingClientRect(),x=r.x+r.width/2,y=r.y+r.height/2,at=document.elementFromPoint(x,y);
          return [x,y,Boolean(at)&&n.contains(at)]}""")
        assert hit, (width, icon, 'covered or clipped')
        page.mouse.click(x, y)
        hint = page.locator('#accessHint')
        assert hint.is_visible() and page.url == url, (width, icon, page.url)
        assert level in hint.inner_text().upper() and level in page.locator('#accessHintUpgrade').inner_text().upper(), (width, icon, hint.inner_text())
        assert node.get_attribute('data-upgrade-plan') and level in (node.get_attribute('aria-label') + ' ' + hint.inner_text()).upper()

    page.evaluate(ACCOUNT, ['rookie', 'active', None])
    page.evaluate("()=>{delete countTest.state.feed.entitlements;repaint();}")
    for icon, css in nodes.items():
        teaser(icon, css, 'PLATINUM' if icon == 'live' else 'SILVER')
    # The owner's published Silver of 2 January 2027: shown, not locked, no access. Every such icon keeps its padlock.
    page.evaluate(ACCOUNT, ['pro', 'active', None])
    page.evaluate("""()=>{const d=countTest.state.ui.dashboard,none={rookie:false,pro:false,elite:true,legend:true,goat:true};
      d.tt_hub.access=none;d.handball_hub.access=none;d.comparator.plans={...none,elite:false};d.bracket_page={plans:none};
      d.mobile_panel.pro={order:d.mobile_panel.rookie.order,hidden:['projects'],locked:['upgrade','info']};repaint();}""")
    for icon, level in dict(tt='GOLD', hb='GOLD', bracket='GOLD', compare='PLATINUM', live='PLATINUM').items():
        teaser(icon, nodes[icon], level)
    if os.getenv('BLINQ_SHOTS'):
        page.evaluate("document.querySelector('#accessHint').hidden=true")
        page.screenshot(path=f"{os.environ['BLINQ_SHOTS']}/silver-{width}.png", clip=dict(x=0, y=0, width=width, height=72))
    page.evaluate("()=>{countTest.state.ui.dashboard.mobile_panel.pro.hidden=['tt','hb'];repaint();}")
    assert not page.locator(nodes['tt']).is_visible() and not page.locator(nodes['hb']).is_visible()
    page.evaluate("()=>{const d=countTest.state.ui.dashboard;d.mobile_panel.pro.hidden=[];d.tt_hub.access={};d.handball_hub.access={};repaint();}")
    for icon in ('tt', 'hb'):
        assert page.locator(nodes[icon]).is_visible() and page.locator(nodes[icon] + ' .comparator-access-lock').is_hidden()
    page.evaluate("""()=>{const d=countTest.state.ui.dashboard;d.tt_hub.access={rookie:false};d.handball_hub.access={rookie:false};d.comparator.plans.pro=true;d.bracket_page={plans:{rookie:false}};}""")
    page.evaluate(ACCOUNT, ['rookie', 'active', None])
    page.evaluate("repaint()")
    if os.getenv('BLINQ_SHOTS'):
        page.evaluate("document.querySelector('#accessHint').hidden=true")
        page.screenshot(path=f"{os.environ['BLINQ_SHOTS']}/teaser-{width}.png", clip=dict(x=0, y=0, width=width, height=72))
    # The published setting allows Results but the server does not yet: that is no reason to offer an upgrade.
    page.evaluate("()=>{countTest.state.ui.elements.SIDEBAR_RESULTS.access.rookie='active';countTest.state.feed.entitlements={results:false};repaint();}")
    assert not page.locator(nodes['results']).is_visible()
    # Results hidden for the level stay hidden whatever the server flag says, in the strip and in the member's card.
    for flag in (False, True):
        for locked in (['results'], []):
            page.evaluate("""([results,locked])=>{const s=countTest.state;s.ui.elements.SIDEBAR_RESULTS.access.rookie='hidden';s.feed.entitlements={results};
              s.ui.dashboard.mobile_panel.rookie={...s.ui.dashboard.mobile_panel.rookie,locked:['upgrade',...locked]};repaint();}""", [flag, locked])
            assert not page.locator(nodes['results']).is_visible(), (width, flag, locked)
            page.evaluate("document.querySelector('#profileAccountLink').click()")
            assert page.locator('#accountDialog [data-panel-item=results]').count() == 0, (width, flag, locked)
            page.evaluate("document.querySelector('#accountDialog').close()")
    page.evaluate("()=>{const s=countTest.state;delete s.feed.entitlements;s.ui.dashboard.mobile_panel.rookie=s.ui.dashboard.mobile_panel.expired;}")
    # Expired and trial accounts get the upgrade even where Bronze has access; the endpoints serve them nothing.
    page.evaluate("()=>{const d=countTest.state.ui.dashboard;d.tt_hub.access={};d.handball_hub.access={};d.bracket_page={};}")
    for status in ('expired', 'trial'):
        page.evaluate(ACCOUNT, ['rookie', status, None])
        page.evaluate("repaint()")
        teaser('tt ' + status, nodes['tt'], 'BRONZE')
        teaser('hb ' + status, nodes['hb'], 'BRONZE')
        if status == 'expired':
            teaser('bracket expired', nodes['bracket'], 'BRONZE')
    page.evaluate(ACCOUNT, ['rookie', 'active', None])
    page.evaluate("repaint()")
    assert page.locator(nodes['tt']).is_visible() and page.locator('#ttNavLink .comparator-access-lock').is_hidden()
    page.close()
    print('PASS teaser', width)


def main():
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True, executable_path=browser_path())
        for width in (390, 1440):
            page = browser.new_page(viewport=dict(width=width, height=950))
            page.route("**/*", panel_route)
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.goto(ORIGIN + "/index.html?lang=sk", wait_until="networkidle")
            page.evaluate(MOCK)
            page.evaluate(SCENARIO, 'elite')
            page.evaluate("countTest.state.feed.account.email='test@example.com'")
            icon = page.locator('#ttNavLink')
            badge = icon.locator('[data-tt-count]')
            assert icon.is_visible() and not badge.is_visible()
            if width > 760:
                order = page.evaluate("[...document.querySelectorAll('.reference-navigation>.nav-icon-link')].map(n=>n.id||n.dataset.route)")
                assert order[:4] == ['predictions', 'ttNavLink', 'hbNavLink', 'results'], order
            page.evaluate("document.querySelector('#profileAccountLink').click()")
            assert page.locator('#accountDialogTitle').inner_text() == 'Profil a nastavenia'
            app = page.locator('#accountDialog [data-blinq-app]')
            assert app.is_visible() and app.locator('.blinq-app-guide').is_hidden()
            page.evaluate("document.querySelector('#accountDialog').close()")
            page.evaluate("document.querySelector('footer [data-blinq-install]').click()")
            assert app.locator('.is-here').get_attribute('aria-expanded') == 'true'
            assert app.locator('.blinq-app-guide').is_visible()
            if os.getenv('BLINQ_SHOTS'):
                page.screenshot(path=f"{os.getenv('BLINQ_SHOTS')}/profile-app-{width}.png")
            page.locator('#accountTab-notify').click()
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
            icon.scroll_into_view_if_needed()
            box = icon.bounding_box()
            assert box['x'] >= 0 and box['x'] + box['width'] <= width
            if folder:
                page.screenshot(path=f'{folder}/icon-{width}.png', clip=dict(x=0, y=0, width=width, height=90))
            icon.click()
            page.wait_for_selector('[data-tt-rank="3"]')
            assert page.url.endswith('#tt')
            assert not badge.is_visible()
            if width > 760:
                assert page.evaluate("[...document.querySelectorAll('.reference-navigation>.nav-icon-link.active')].map(n=>n.id)") == ['ttNavLink']
                page.locator('.reference-navigation [data-route=predictions]').click()
                assert page.evaluate("[...document.querySelectorAll('.reference-navigation .active')].map(n=>n.dataset.route)") == ['predictions']
            page.evaluate("document.querySelector('#profileAccountLink').click()")
            page.wait_for_function("document.querySelector('#accountDialog [data-tt-notify-toggle]').checked")
            page.locator('#accountTab-notify').click()
            toggle.uncheck()
            page.wait_for_function("window.tt===false")
            page.evaluate("document.querySelector('#accountDialog').close()")
            check_notice(page, width)
            check_panel(page, width)
            assert page.evaluate('calls') == [['on', 'tt'], ['off', 'tt']]
            assert not errors, errors
            page.close()
            print('PASS', width)
            check_admin(browser, width)
        check_admin(browser, 320)
        for width in (320, 390, 1440):
            check_teaser(browser, width)
            check_level_preview(browser, width)


if __name__ == '__main__':
    main()
