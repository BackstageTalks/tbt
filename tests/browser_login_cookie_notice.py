"""The cookie notice on the sign-in screen covers no control, in any form, size or language."""
import os

from playwright.sync_api import expect, sync_playwright
from browser_runtime_r43 import ORIGIN, browser_path
from browser_ui_audit_wave1 import route_request, shot

SIZES = [(360, 640), (390, 844), (640, 360), (768, 1024), (1280, 900), (1440, 900)]
CONTROLS = {
    'login': ['#authEmail', '#authPassword', '#authPasswordToggle', '#authSubmit', '#switchSignup', '#switchReset'],
    'signup': ['#authName', '#authEmail', '#authPassword', '#authLegalConsent', '#authSubmit', '#switchSignup'],
    'reset': ['#authEmail', '#authSubmit', '#switchSignup'],
}
NOTICE = ['#cookieConsent [data-public-content]', '#cookieEssentialOnly', '#cookieAcceptAnalytics']
HIT = """n=>{n.scrollIntoView({block:'nearest'});const r=n.getBoundingClientRect(),h=document.elementFromPoint(r.x+r.width/2,r.y+r.height/2);
  return n.contains(h)||Boolean(h&&h.closest('label')?.contains(n));}"""


def check(browser, width, height, lang):
    context = browser.new_context(viewport={'width': width, 'height': height}, has_touch=width < 800, service_workers='block')
    context.route('**/*', route_request)
    page, errors = context.new_page(), []
    page.on('pageerror', lambda e: errors.append(str(e)))
    page.goto(f'{ORIGIN}/?lang={lang}', wait_until='networkidle')
    page.wait_for_function('window.wave1&&wave1.state.ui')
    page.evaluate("document.querySelector('#bootSplash')?.remove()")
    where = (width, height, lang)
    for mode, controls in CONTROLS.items():
        page.evaluate("m=>{localStorage.removeItem('blinq_cookie_consent_v1');wave1.auth(m);wave1.state.authEnabled=true;document.querySelector('#authSubmit').disabled=false;wave1.renderCookieConsent()}", mode)
        page.locator('#authDialog').evaluate('n=>n.scrollTop=0')
        shot(page, f'login-{mode}-{height}-{lang}', width)
        expect(page.locator('#cookieConsent')).to_be_visible()
        assert page.evaluate("document.querySelector('#authForm').previousElementSibling.id") == 'cookieConsent'
        for control in controls + NOTICE:
            assert page.locator(control).evaluate(HIT), (where, mode, control)
        for control in NOTICE:
            assert page.locator(control).bounding_box()['height'] >= 44, (where, control)
        assert page.locator('#authDialog').evaluate('n=>n.scrollWidth<=n.clientWidth+1'), (where, mode)
    # Text typed before the notice is answered stays.
    page.locator('#authEmail').fill('synthetic@example.test')
    page.locator(NOTICE[0]).click()
    expect(page.locator('#publicContentDialog')).to_be_visible()
    page.locator('#publicContentDialogClose').click()
    expect(page.locator('#cookieConsent')).to_be_visible()
    page.evaluate("document.querySelector('#authDialog').close()")
    page.wait_for_function("document.querySelector('#cookieConsent').parentNode===document.body")
    # After sign-in it is the usual notice of the page again.
    assert page.locator('#cookieConsent').evaluate('n=>getComputedStyle(n).position') == 'fixed', where
    page.evaluate("wave1.auth('login')")
    assert page.locator('#authEmail').input_value() == 'synthetic@example.test'
    page.locator('#cookieEssentialOnly').click()
    expect(page.locator('#cookieConsent')).to_be_hidden()
    assert page.evaluate("localStorage.getItem('blinq_cookie_consent_v1')") == 'essential', where
    shot(page, f'login-answered-{height}-{lang}', width)
    assert not errors, errors
    context.close()
    print('PASS login cookie notice', *where)


if __name__ == '__main__':
    with sync_playwright() as pw:
        chromium = pw.chromium.launch(executable_path=browser_path())
        for size in SIZES:
            check(chromium, *size, 'sk')
        for language in ('cz', 'en', 'de', 'pl', 'hu'):
            check(chromium, 360, 640, language)
        chromium.close()
