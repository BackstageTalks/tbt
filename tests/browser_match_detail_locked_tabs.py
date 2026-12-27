"""Match detail: a locked tab keeps its name and the needed level apart, in all languages. Synthetic data only."""
from playwright.sync_api import expect, sync_playwright
from browser_runtime_r43 import ORIGIN, browser_path
from browser_ui_audit_wave1 import route_request, shot

OPEN = """level=>{document.querySelector('#bootSplash')?.remove();document.querySelector('#cookieConsent')?.remove();document.querySelectorAll('dialog[open]').forEach(d=>d.close());
  document.querySelector('#appShell').hidden=false;const s=wave1.state;s.feed.account={status:'active',plan:level};s.ui.dashboard.match_detail.plans.rookie=true;
  Object.assign(s.ui.dashboard.match_detail.sections,{overview:'rookie',statistics:'pro',radar:'elite',history:'legend'});
  const m={event_id:'locked-tabs',tour:'ATP',tournament:'Synthetic',surface:'hard',scheduled_at:'2026-11-17T18:50:00Z',player1:{id:'101',name:'Synthetic Alpha',ranking:165},player2:{id:'102',name:'Synthetic Omega',ranking:203},
    p1:'Synthetic Alpha',p2:'Synthetic Omega',pick:'Synthetic Alpha',selection_id:'101',probability:.755,model_probability:.755,section:'top_daily',market:'match_winner',signals:[],__liveIntelligenceLoaded:true};
  wave1.openMatch(m,'daily',m,true);}"""
READ = """()=>[...document.querySelectorAll('#matchDialog .match-detail-tabs button')].map(b=>{const box=n=>{const r=n.getBoundingClientRect();return {l:r.left,r:r.right,t:r.top,b:r.bottom,w:r.width,h:r.height}};
  const s=b.querySelector('small'),c=s&&getComputedStyle(s);return {button:box(b),name:box(b.querySelector('span')),level:s&&box(s),text:s?.textContent,size:c&&parseFloat(c.fontSize),color:c?.color,locked:b.classList.contains('is-locked')}})"""


def check(browser, width, height, lang):
    context = browser.new_context(viewport={'width': width, 'height': height}, has_touch=width < 900, service_workers='block')
    context.route('**/*', route_request)
    page, errors = context.new_page(), []
    page.on('pageerror', lambda e: errors.append(str(e)))
    page.goto(f'{ORIGIN}/?lang={lang}', wait_until='networkidle')
    page.wait_for_function('window.wave1&&wave1.state.ui')
    for level, locked in (('rookie', 3), ('pro', 2), ('elite', 1), ('legend', 0)):
        page.evaluate(OPEN, level)
        tabs, where = page.locator('#matchDialog .match-detail-tabs'), (width, lang, level)
        expect(tabs).to_be_visible()
        seen = page.evaluate(READ)
        assert [t['locked'] for t in seen].count(True) == locked, (where, seen)
        for tab in seen:
            b = tab['button']
            assert b['h'] >= 44 - .5, (where, tab)
            assert tab['name']['l'] >= b['l'] - .5 and tab['name']['r'] <= b['r'] + .5, (where, tab)
            if tab['locked']:
                assert tab['name']['b'] <= tab['level']['t'] + .5, (where, tab)     # under the name, never glued to it
                assert tab['level']['b'] <= b['b'] and tab['level']['r'] <= b['r'], (where, tab)
                assert tab['text'] and tab['size'] >= 10, (where, tab)
        assert page.locator('#matchDialog').evaluate('n=>n.scrollWidth<=n.clientWidth+1'), where
        if level == 'rookie':
            shot(page, f'detail-locked-{lang}', width)
            # Still a gate: a tap shows the lock, never the content.
            page.locator('#matchDialog [data-match-tab="radar"]').click()
            assert page.locator('#matchDialog .match-detail-radar').count() == 0, where
    assert not errors, errors
    context.close()
    print('PASS locked detail tabs', width, height, lang)


if __name__ == '__main__':
    with sync_playwright() as pw:
        chromium = pw.chromium.launch(executable_path=browser_path())
        for language in ('sk', 'cz', 'en', 'de', 'pl', 'hu'):
            check(chromium, 360, 640, language)
        for size in ((390, 844), (768, 1024), (1280, 900), (1440, 900)):
            check(chromium, *size, 'sk')
        chromium.close()
