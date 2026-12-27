"""The account page a member sees when a payment link is missing: readable and usable. Synthetic data only."""
from urllib.parse import urlparse

from playwright.sync_api import sync_playwright
from browser_runtime_r43 import ORIGIN, WEB, browser_path, static_route
from browser_ui_audit_wave1 import shot


def route_request(route):
    if urlparse(route.request.url).path == '/app.js':
        source = (WEB / 'app.js').read_text(encoding='utf-8')
        assert source.count('  boot();') == 1
        route.fulfill(content_type='application/javascript', body=source.replace(
            '  boot();', '  window.accountTest={state,setRoute,showUpgradePrompt};\n  boot();'))
    else:
        static_route(route)


def check(browser, width):
    touch = width < 900
    context = browser.new_context(viewport={'width': width, 'height': 844}, has_touch=touch, service_workers='block')
    context.route('**/*', route_request)
    page, errors = context.new_page(), []
    page.on('pageerror', lambda e: errors.append(str(e)))
    page.goto(ORIGIN + '/?lang=sk', wait_until='networkidle')
    page.wait_for_function('window.accountTest&&accountTest.state.ui')
    for plan in ('rookie', 'pro', 'elite', 'legend', 'goat'):
        page.evaluate("""plan=>{document.querySelector('#bootSplash')?.remove();document.querySelector('#cookieConsent')?.remove();document.querySelectorAll('dialog[open]').forEach(d=>d.close());
          document.querySelector('#appShell').hidden=false;const s=accountTest.state;
          s.feed={...(s.feed||{}),account:{status:'active',plan,email:'synthetic.member@example.test',email_verified:true,created_at:'2026-10-01T10:00:00Z',expires_at:new Date(Date.now()+20*864e5).toISOString()}};
          for(const id of ['pro','elite','legend','goat'])s.ui.plans[id].url=id==='elite'?'https://example.test/pay':'';
          accountTest.setRoute('home',false);if(plan==='rookie')accountTest.showUpgradePrompt('pro');else accountTest.setRoute('account',true);}""", plan)
        if plan == 'rookie':        # the way a member really gets here
            page.locator('#upgradeDialog .plan-pro [data-upgrade-account-route]').click()
        page.wait_for_selector('#routePanel .account-facts')
        page.wait_for_timeout(150)
        seen = page.evaluate("""()=>{const box=n=>{const r=n.getBoundingClientRect();return {l:r.left,r:r.right,t:r.top,b:r.bottom,w:r.width,h:r.height}},q=s=>[...document.querySelectorAll('#routePanel '+s)];
          return {facts:q('.account-facts>span').map(n=>({row:box(n),label:box(n.children[0]),value:box(n.children[1])})),
            buttons:q(':is(.membership-cta,.account-access-actions .btn,.account-profile-form-v676 .btn)').map(n=>({...box(n),text:n.textContent,fits:n.scrollWidth<=n.clientWidth+1})),
            cards:q('.membership-card').map(box),notify:q('.account-notify p').map(n=>n.getBoundingClientRect().width),wide:document.documentElement.scrollWidth-innerWidth}}""")
        where = (width, plan)
        assert len(seen['facts']) == 3 and len(seen['cards']) == 5, where
        for above, below in zip(seen['facts'], seen['facts'][1:]):
            assert above['row']['b'] <= below['row']['t'] + 1, where
        assert all(f['label']['r'] + 8 <= f['value']['l'] for f in seen['facts']), (where, seen['facts'])
        least = 44 if touch else 24
        assert seen['buttons'] and all(b['h'] >= least and b['w'] >= least and b['fits'] for b in seen['buttons']), (where, seen['buttons'])
        assert max(c['w'] for c in seen['cards']) - min(c['w'] for c in seen['cards']) <= 1, (where, seen['cards'])
        assert min(seen['notify']) >= 100, (where, seen['notify'])
        assert seen['wide'] <= 1, where
        if plan == 'rookie':
            shot(page, 'account-page', width)
            assert page.locator('#routePanel .plan-elite .membership-cta').get_attribute('href') == 'https://example.test/pay'
    assert not errors, errors
    context.close()
    print('PASS account fallback page', width)


if __name__ == '__main__':
    with sync_playwright() as pw:
        chromium = pw.chromium.launch(executable_path=browser_path())
        for size in (360, 390, 768, 1280, 1440):
            check(chromium, size)
        chromium.close()
