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
                assert order[:3] == ['predictions', 'ttNavLink', 'results'], order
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
            panel = page.locator('#accountDialog [data-panel-settings]')
            assert panel.locator('input:checked').count() == 9
            items = ('tt', 'upgrade') if width < 760 else ('tt', 'results', 'compare')
            for item in items:
                panel.locator(f'[data-panel-item={item}]').uncheck()
            if folder:
                panel.scroll_into_view_if_needed()
                page.screenshot(path=f'{folder}/panel-{width}.png')
            page.evaluate("document.querySelector('#accountDialog').close()")
            assert not icon.is_visible()
            assert not page.locator('.reference-navigation [data-route=results]').is_visible()
            assert page.locator('#profileButton').is_visible()
            if folder:
                page.screenshot(path=f'{folder}/hidden-{width}.png', clip=dict(x=0, y=0, width=width, height=90))
            # The logo menu still lists what the panel hides.
            page.locator('.header-top .brand').click()
            menu = page.locator('dialog[open]').inner_text()
            assert 'Stolný tenis' in menu and 'Výsledky' in menu and 'Porovnávač' in menu, menu
            if folder:
                page.screenshot(path=f'{folder}/menu-{width}.png')
            page.keyboard.press('Escape')
            page.evaluate("document.querySelector('#profileAccountLink').click()")
            for item in items:
                panel.locator(f'[data-panel-item={item}]').check()
            page.evaluate("document.querySelector('#accountDialog').close()")
            assert icon.is_visible() and page.evaluate("localStorage.getItem('blinq.panel.hidden')") is None
            assert page.evaluate('calls') == [['on', 'tt'], ['off', 'tt']]
            # Desktop Admin shares the phone menu class but must list every icon.
            page.evaluate("document.body.classList.add('blinq-admin')")
            page.wait_for_function("document.body.classList.contains('bqm-enabled')")
            page.evaluate("document.querySelector('#profileAccountLink').click()")
            assert panel.locator('label:visible').count() == (4 if width < 760 else 9)
            page.evaluate("document.querySelector('#accountDialog').close();document.body.classList.remove('blinq-admin')")
            # Upgrade can be hidden from Silver up, never on Bronze or an expired account.
            for plan, status, free in (('rookie', 'active', True), ('rookie', 'trial', True), ('elite', 'expired', True),
                                       ('pro', 'active', False), ('elite', 'active', False)):
                page.evaluate("""([plan,status])=>{localStorage.setItem('blinq.panel.hidden','["upgrade"]');
                  Object.assign(countTest.state.feed.account,{plan,status});countTest.refreshTopPlanCta();}""", [plan, status])
                assert page.locator('#topUpgradeButton').is_visible() is free, (plan, status)
                page.evaluate("document.querySelector('#profileAccountLink').click()")
                assert panel.locator('[data-panel-item=upgrade]').count() == (0 if free else 1), (plan, status)
                page.evaluate("document.querySelector('#accountDialog').close()")
            assert not errors, errors
            page.close()
            print('PASS', width)


if __name__ == '__main__':
    main()
