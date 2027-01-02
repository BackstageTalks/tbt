"""Owner's rule of 2 January 2027 for every header icon and level, real member and Admin preview, phone and desktop:
Zobraziť decides whether the icon is shown, Prístupy whether it opens or carries a padlock, Zamknúť pozíciu neither."""
import os
from itertools import combinations, product

from browser_tt_notify import ACCOUNT, ALL, MOCK, ORIGIN, SCENARIO, browser_path, panel_route, sync_playwright

LEVELS = ('expired', 'rookie', 'pro', 'elite', 'legend', 'goat')
MEMBERS = LEVELS[1:]
GATED = ('live', 'tt', 'hb', 'results', 'bracket', 'compare')  # switched in Prístupy or INFO & LIVE; `info` only follows membership
SETUP = """([level,show,access,lock,preview])=>{const s=countTest.state,u=s.ui,d=u.dashboard,all=%s,hierarchy=['rookie','pro','elite','legend','goat'];
  const on=Object.fromEntries(hierarchy.map(id=>[id,id===level?access:true]));
  d.mobile_panel={[level]:{order:all,hidden:show?[]:all,locked:lock?all:[]}};
  d.tt_hub={...d.tt_hub,enabled:true,access:on};d.handball_hub={...d.handball_hub,enabled:true,access:on};
  d.comparator={plans:{...on,expired:false}};d.bracket_page={plans:on};
  // `hidden` is the older value for Results; it must behave like any level without access.
  u.elements.SIDEBAR_RESULTS.access={...Object.fromEntries(hierarchy.map(id=>[id,on[id]?'active':lock?'hidden':'locked'])),expired:'hidden'};
  u.notifications={...u.notifications,enabled:true,live_min_level:access||level==='goat'?'rookie':hierarchy[hierarchy.indexOf(level)+1]};
  u.plans.goat={...u.plans.goat,enabled:true,url:'https://example.com/pay'};
  const a=s.feed.account;s.previewPlan=null;
  if(preview){Object.assign(a,{role:'admin',is_admin:true,plan:'admin',status:'active'});s.previewPlan=level;delete s.feed.entitlements;}
  else{Object.assign(a,{role:'user',is_admin:false,plan:level==='expired'?'rookie':level,status:level==='expired'?'expired':'active'});
    s.feed.entitlements={results:level!=='expired'&&access};}
  countPanel.renderInsightBell();countPanel.paintHB();countPanel.paintTTLock();countPanel.setRoute('predictions');countTest.refreshTopPlanCta();}""" % ALL
NODES = dict(tennis='[data-route=predictions]', results='[data-route=results]', bracket='[data-route=bracket]', compare='[data-route=compare]',
             live='#insightShortcut', upgrade='#topUpgradeButton', tt='#ttNavLink', hb='#hbNavLink', info='#insightBell', projects='#bqm-projects')
READ = """nodes=>{const rail=document.querySelector('#headerIconRail');return Object.fromEntries(Object.entries(nodes).map(([id,css])=>{
  const n=rail.querySelector(css),box=n?.getClientRects()[0];if(!box||getComputedStyle(n).visibility==='hidden')return [id,null];
  const lock=[...n.querySelectorAll('.comparator-access-lock,.live-access-lock')].some(x=>{const r=x.getBoundingClientRect();return r.width>=11&&r.height>=11&&Number(getComputedStyle(x).opacity)>0});
  return [id,{lock,offer:id!=='upgrade'&&n.dataset.upgradePlan||''}]}))}"""

CLOSE_ALL = """()=>{const s=countTest.state,u=s.ui,d=u.dashboard,off=Object.fromEntries(['rookie','pro','elite','legend','goat'].map(id=>[id,false]));
  d.tt_hub.access=off;d.handball_hub.access=off;d.comparator={plans:{...off,expired:false}};d.bracket_page={plans:off};
  Object.keys(off).forEach(id=>{u.elements.SIDEBAR_RESULTS.access[id]='locked';});countPanel.paintHB();countPanel.paintTTLock();countPanel.setRoute('predictions');countTest.refreshTopPlanCta();}"""


def opens(level, access, icon):
    if icon in ('tennis', 'upgrade', 'projects'):
        return True
    if level == 'expired':
        return False
    return icon == 'info' or access or (icon == 'live' and level == 'goat')  # the highest level always has Live


def above(level, open_levels=MEMBERS, on_sale=MEMBERS):
    later = MEMBERS[MEMBERS.index(level) + 1:] if level in MEMBERS else MEMBERS
    return next((x for x in later if x in open_levels and x in on_sale), '')


def check_targets(page):
    """Any mix of open and closed levels: the offer is the nearest higher level that opens the section, or there is none."""
    checked = 0
    paint = """([level,open,off,preview])=>{const s=countTest.state,u=s.ui,d=u.dashboard,on=Object.fromEntries(['rookie','pro','elite','legend','goat'].map(id=>[id,open.includes(id)]));
      d.tt_hub.access=on;d.handball_hub.access=on;d.comparator={plans:{...on,expired:false}};d.bracket_page={plans:on};
      u.elements.SIDEBAR_RESULTS.access={...Object.fromEntries(Object.entries(on).map(([id,yes])=>[id,yes?'active':'locked'])),expired:'locked'};
      Object.keys(on).forEach(id=>{u.plans[id]={...u.plans[id],enabled:id!==off};});
      if(!preview)s.feed.entitlements={results:on[level]===true};
      countPanel.paintHB();countPanel.paintTTLock();countPanel.setRoute('predictions');countTest.refreshTopPlanCta();}"""
    for preview, level in product((False, True), LEVELS):
        page.evaluate(SETUP, [level, True, False, False, preview])
        for size in range(len(MEMBERS) + 1):
            for open_levels in combinations(MEMBERS, size):
                for off in ('', 'elite') if level != 'elite' else ('',):
                    page.evaluate(paint, [level, list(open_levels), off, preview])
                    seen = page.evaluate(READ, NODES)
                    want = '' if level in open_levels else above(level, open_levels, [x for x in MEMBERS if x != off])
                    for icon in ('tt', 'hb', 'results', 'bracket', 'compare'):
                        case = (preview, level, open_levels, off, icon, seen[icon], want)
                        assert seen[icon]['lock'] == (level not in open_levels) and seen[icon]['offer'] == want, case
                        checked += 1
        # Closed everywhere above: the click only says so, without an upgrade and without leaving the page.
        page.evaluate(paint, [level, [], '', preview])
        for icon in ('tt', 'hb', 'results', 'bracket', 'compare'):
            page.evaluate("()=>{document.querySelector('#accessHint').hidden=true;document.querySelector('#upgradeDialog')?.close?.()}")
            before = page.url
            page.locator('#headerIconRail ' + NODES[icon]).evaluate('n=>n.click()')
            assert page.url == before and not page.locator('#accessHint').is_visible() and not page.locator('#upgradeDialog').is_visible(), (level, icon)
        for route, css in dict(results='', bracket='.comparator-locked-inline', compare='.comparator-locked-inline').items():
            page.evaluate("r=>countPanel.setRoute(r)", route)
            if css:
                text = page.locator('#routePanel ' + css).inner_text()
                assert 'nedostupné' in text and page.locator('#routePanel [data-upgrade-plan]').count() == 0, (level, route, text)
            else:
                assert page.evaluate('countTest.state.route') != route, (level, route)
        page.evaluate("countPanel.setRoute('predictions')")
    page.evaluate("()=>{const p=countTest.state.ui.plans;Object.keys(p).forEach(id=>{p[id].enabled=true;});}")
    return checked


def main():
    checked = 0
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=browser_path())
        for width in (390, 1440):
            page = browser.new_page(viewport=dict(width=width, height=900))
            errors = []
            page.on('pageerror', lambda e: errors.append(str(e)))
            page.route('**/*', panel_route)
            page.goto(ORIGIN + '/index.html?lang=sk', wait_until='networkidle')
            page.evaluate(MOCK)
            page.evaluate(SCENARIO, 'elite')
            page.evaluate(ACCOUNT, ['elite', 'active', None])
            member = page.evaluate("Boolean(document.querySelector('#bqm-projects')?.getClientRects().length)")
            for level, show, access, lock, preview in product(LEVELS, (True, False), (True, False), (True, False), (False, True)):
                case = (width, level, dict(show=show, access=access, lock=lock, preview=preview))
                page.evaluate(SETUP, [level, show, access, lock, preview])
                seen = page.evaluate(READ, NODES)
                for icon in ALL:
                    if icon == 'projects' and not member:
                        continue  # exists for members of a project group only
                    state, free = seen[icon], opens(level, access, icon)
                    assert bool(state) == show, (case, icon, state)
                    if show:
                        assert state['lock'] == (not free), (case, icon, state)
                        # All other levels are open here, so the offer is the next level; nothing lies above the highest one.
                        assert state['offer'] == ('' if free else above(level)), (case, icon, state)
                    checked += 1
                if show and not access and lock and not preview and level != 'goat':
                    for icon in GATED + ('info',):
                        if opens(level, access, icon):
                            continue
                        before = page.url
                        page.locator('#headerIconRail ' + NODES[icon]).evaluate('n=>n.click()')
                        assert page.locator('#accessHint').is_visible() and page.url == before, (case, icon)
                        page.locator('#accessHintClose').click()
                    page.evaluate("countPanel.setRoute('results')")
                    assert page.evaluate('countTest.state.route') != 'results', (case, 'direct results route')
                    page.evaluate("countPanel.setRoute('predictions')")
                if os.getenv('BLINQ_SHOTS') and show and not access and not lock and not preview:
                    page.screenshot(path=f"{os.environ['BLINQ_SHOTS']}/matrix-{level}-{width}.png", clip=dict(x=0, y=0, width=width, height=72))
            if width == 1440:
                checked += check_targets(page)
            # The Admin list and its picture say the same as the real header.
            for level, show, access, lock in product(LEVELS, (True, False), (True, False), (True, False)):
                page.evaluate(SETUP, [level, show, access, lock, True])
                # Once with every level above closed as well, where the Admin text must not promise an upgrade.
                if not access and not lock:
                    page.evaluate(CLOSE_ALL)
                real = page.evaluate(READ, NODES)
                page.evaluate("""level=>{const s=countTest.state;s.previewPlan=null;s.route='admin';s.adminTab='panel';s.adminPlan=level;window.box=window.box||document.body.appendChild(document.createElement('div'));box.innerHTML=countTest.renderAdminRoute();}""", level)
                drawn = page.evaluate("()=>Object.fromEntries([...box.querySelectorAll('[data-admin-panel-icon]')].map(n=>[n.dataset.adminPanelIcon,Boolean(n.querySelector('.admin-panel-padlock'))]))")
                rows = page.evaluate("()=>Object.fromEntries([...box.querySelectorAll('[data-admin-panel-item]')].map(n=>[n.dataset.adminPanelItem,n.querySelector('small').textContent]))")
                notes = page.evaluate("()=>[...box.querySelectorAll('.admin-panel-notes li')].map(n=>n.textContent)")
                page.evaluate("()=>{box.innerHTML='';countTest.state.route='predictions'}")
                for icon in ALL:
                    if icon == 'projects':
                        continue
                    assert (icon in drawn) == bool(real[icon]) and drawn.get(icon, False) == bool(real[icon] and real[icon]['lock']), (width, level, show, access, lock, icon, drawn, real[icon])
                    if real[icon] and real[icon]['lock']:
                        says = 'So zámkom, ponúka upgrade' if real[icon]['offer'] else 'So zámkom, bez ponuky upgradu'
                        assert rows[icon].startswith(says), (width, level, icon, rows[icon], real[icon])
                        assert any(x.startswith(says + ':') for x in notes), (width, level, icon, notes)
                    checked += 1
            # Fail closed, never an upgrade offer: the server has not confirmed Results yet, or a module is off for everyone.
            page.evaluate(SETUP, ['elite', True, True, False, False])
            page.evaluate("()=>{const s=countTest.state;s.feed.entitlements={results:false};s.ui.notifications.enabled=false;s.ui.dashboard.handball_hub.enabled=false;countPanel.renderInsightBell();countPanel.paintHB();countPanel.setRoute('predictions');countTest.refreshTopPlanCta();}")
            seen = page.evaluate(READ, NODES)
            assert not any(seen[icon] for icon in ('results', 'live', 'info', 'hb')) and seen['compare'], seen
            assert not errors, errors
            page.close()
        browser.close()
    print('PASS', checked, 'icon states')


if __name__ == '__main__':
    main()
