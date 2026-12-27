"""UI audit #2719, first wave: the fixed screens stay readable and usable. Synthetic data only."""
import os
from urllib.parse import urlparse

from playwright.sync_api import expect, sync_playwright
from browser_runtime_r43 import WEB, ORIGIN, static_route, browser_path

SHOTS = os.getenv('BLINQ_SHOTS')


def route_request(route):
    if urlparse(route.request.url).path == '/app.js':
        source = (WEB / 'app.js').read_text(encoding='utf-8')
        marker = '  boot();'
        assert source.count(marker) == 1
        route.fulfill(content_type='application/javascript', body=source.replace(
            marker, '  window.wave1={state,auth,openMatch,showUpgradePrompt,renderCookieConsent,renderTelegramGroupsPanel,'
                    'renderSystemFooterStatus,ttDetails};\n' + marker))
    else:
        static_route(route)


def shot(page, name, width):
    if SHOTS:
        os.makedirs(SHOTS, exist_ok=True)
        page.screenshot(path=f'{SHOTS}/{name}-{width}.png')


def check(browser, width):
    context = browser.new_context(viewport={'width': width, 'height': 844}, service_workers='block')
    context.route('**/*', route_request)
    page, errors = context.new_page(), []
    page.on('pageerror', lambda e: errors.append(str(e)))
    page.goto(ORIGIN + '/?lang=sk', wait_until='networkidle')
    page.wait_for_function('window.wave1&&wave1.state.ui')
    page.evaluate("document.querySelector('#bootSplash')?.remove()")

    # Sign-in: the cookie notice can be read and used, and covers no control of the form.
    page.evaluate("localStorage.removeItem('blinq_cookie_consent_v1');wave1.auth('login');wave1.renderCookieConsent()")
    notice = page.locator('#authDialog > #cookieConsent')
    expect(notice).to_be_visible()
    shot(page, 'login', width)
    # Scrolled to its end, the sign-in card ends above the notice.
    page.locator('#authDialog').evaluate('n=>n.scrollTop=n.scrollHeight')
    assert page.evaluate("document.querySelector('#authLanguages').getBoundingClientRect().bottom<=document.querySelector('#cookieConsent').getBoundingClientRect().top+1"), width
    shot(page, 'login-end', width)
    page.locator('#cookieEssentialOnly').click()
    expect(page.locator('#cookieConsent')).to_be_hidden()
    page.evaluate("document.querySelector('#authDialog').close()")
    page.wait_for_function("document.querySelector('#cookieConsent').parentNode===document.body")
    page.evaluate("document.querySelector('#appShell').hidden=false")

    # A Telegram group without a link keeps its text and stays inside the card.
    boxes = page.evaluate("""()=>{const s=wave1.state;s.feed={...(s.feed||{}),account:{status:'active',plan:'pro'}};
      s.ui={...s.ui,telegram_groups:{enabled:true,groups:[{title:'BlinQ komunita',description:'Denné predikcie a novinky',url:'',min_plan:'rookie'}]}};
      wave1.renderTelegramGroupsPanel();const h=document.querySelector('#telegramGroupsPanel');h.hidden=false;h.closest('[hidden]')?.removeAttribute('hidden');
      const r=q=>{const b=h.querySelector(q).getBoundingClientRect();return {l:b.left,r:b.right,t:b.top,b:b.bottom,w:b.width}};
      return {copy:r('.tg-group-copy'),cta:r('.tg-group-cta'),card:r('.tg-group-card')};}""")
    copy, cta, card = boxes['copy'], boxes['cta'], boxes['card']
    assert copy['w'] >= 120 and cta['r'] <= card['r'] + 1, (width, boxes)
    assert copy['r'] <= cta['l'] + 1 or copy['b'] <= cta['t'] + 1, (width, boxes)
    page.locator('#telegramGroupsPanel').scroll_into_view_if_needed()
    shot(page, 'telegram', width)

    # The footer says so when there is no connection, and recovers.
    page.evaluate("wave1.state.feed.match_status_updated_at=new Date().toISOString();wave1.renderSystemFooterStatus()")
    expect(page.locator('#footerHealthLabel')).not_to_contain_text('OFFLINE')
    context.set_offline(True)
    expect(page.locator('#footerHealthLabel')).to_contain_text('OFFLINE')
    assert page.locator('#footerSystemStatus').evaluate("n=>n.classList.contains('is-stale')")
    context.set_offline(False)
    expect(page.locator('#footerHealthLabel')).not_to_contain_text('OFFLINE')

    # Upgrade: nothing to scroll sideways.
    page.evaluate("wave1.showUpgradePrompt('elite')")
    dialog = page.locator('#upgradeDialog')
    expect(dialog).to_be_visible()
    assert dialog.evaluate('n=>{n.scrollLeft=99;return n.scrollLeft}') == 0, width
    assert dialog.evaluate("n=>[...n.querySelectorAll('.upgrade-feature-list li,.upgrade-tier-description')].every(e=>parseFloat(getComputedStyle(e).fontSize)>=12)")
    texts = dialog.locator('.upgrade-tier-card').evaluate_all("n=>n.map(c=>[...c.querySelectorAll('.upgrade-tier-copy span,.upgrade-tier-description,.upgrade-feature-heading')].map(e=>e.textContent.trim()))")
    assert texts and all(len(t) == len(set(t)) for t in texts), texts
    assert dialog.locator('.upgrade-tier-copy span').evaluate_all('n=>n.every(e=>e.scrollHeight<=e.clientHeight+1)')
    page.wait_for_timeout(400)
    shot(page, 'upgrade', width)
    page.evaluate("document.querySelector('#upgradeDialog').close()")

    # Match detail: the sticky tabs are solid on a phone and long values are complete.
    page.evaluate("""()=>{const s=wave1.state;s.feed.account={is_admin:true,role:'admin',plan:'admin',status:'active'};
      s.ui.dashboard.match_detail.plans.rookie=true;for(const k of ['overview','statistics','radar','history'])s.ui.dashboard.match_detail.sections[k]='rookie';
      const m={event_id:'wave1',tour:'ATP',tournament:'Synthetic',surface:'hard',scheduled_at:'2026-11-17T18:50:00Z',
        player1:{id:'101',name:'Synthetic Alpha',ranking:165},player2:{id:'102',name:'Synthetic Omega',ranking:203},p1:'Synthetic Alpha',p2:'Synthetic Omega',
        pick:'Synthetic Alpha',selection_id:'101',probability:.755,model_probability:.755,section:'top_daily',market:'match_winner',signals:[],__liveIntelligenceLoaded:true};
      wave1.openMatch(m,'daily',m,true);}""")
    tabs = page.locator('#matchDialog .match-detail-tabs')
    expect(tabs).to_be_visible()
    if width <= 760:
        assert tabs.evaluate('n=>getComputedStyle(n).backgroundColor') == 'rgb(6, 32, 28)', width
    assert tabs.locator('button').evaluate_all('n=>n.every(b=>b.getBoundingClientRect().height>=44)')
    fits = page.evaluate("""()=>{const g=document.createElement('div');g.className='ace-detail-grid';
      g.innerHTML='<div class="ace-detail-metric"><small>Projekcia</small><strong>Synthetic Player Alpha 11.4 – Synthetic Player Omega 9.8 (spolu 21.2)</strong></div>';
      document.querySelector('#matchDialog .match-detail-shell').append(g);const e=g.querySelector('strong');return e.scrollWidth<=e.clientWidth&&e.scrollHeight<=e.clientHeight+1;}""")
    assert fits, width
    page.locator('#matchDialog').evaluate('n=>{const s=[n,...n.querySelectorAll("*")].find(e=>e.scrollHeight>e.clientHeight+80&&/auto|scroll/.test(getComputedStyle(e).overflowY));if(s)s.scrollTop=260}')
    page.wait_for_timeout(600)
    shot(page, 'detail', width)
    page.evaluate("document.querySelector('#matchDialog').close()")

    # Results: a keyboard user sees the focused category; an unusable button looks unusable.
    looks = page.evaluate("""()=>{document.body.classList.add('blinq-route');const h=document.createElement('div');h.className='results-filter-field';
      h.innerHTML='<details open class="results-category-picker"><summary>x</summary><div class="results-category-options"><label><input type="checkbox" id="w1a">A</label></div></details><dialog id="resultsRangeDialog"><footer><button class="btn-primary" data-range-apply disabled>Použiť</button></footer></dialog>';
      document.querySelector('#appShell').prepend(h);const b=h.querySelector('[data-range-apply]');h.querySelector('dialog').show();
      const c=getComputedStyle(b);return [c.backgroundImage,c.cursor];}""")
    assert looks == ['none', 'not-allowed'], looks
    page.evaluate("document.querySelector('#resultsRangeDialog').close();document.querySelector('.results-category-picker summary').focus()")
    page.keyboard.press('Tab')
    assert page.evaluate("document.activeElement.id==='w1a'&&getComputedStyle(document.activeElement.closest('label')).outlineStyle") == 'solid', width

    # The small table tennis bubble goes away when the keyboard moves on.
    page.evaluate("""()=>{const b=document.createElement('button');b.id='w1b';const p=document.createElement('div');p.id='ttPopover';
      p.innerHTML='<button id="w1c">x</button>';document.body.append(p,b);document.querySelector('#w1c').focus();}""")
    assert page.locator('#ttPopover').count() == 1
    page.evaluate("document.querySelector('#w1b').focus()")
    assert page.locator('#ttPopover').count() == 0
    assert page.evaluate('document.documentElement.scrollWidth<=innerWidth+1'), width
    assert not errors, errors
    context.close()
    print('PASS UI audit wave 1', width)


if __name__ == '__main__':
    with sync_playwright() as pw:
        chromium = pw.chromium.launch(executable_path=browser_path())
        for size in (360, 390, 1280):
            check(chromium, size)
        chromium.close()
