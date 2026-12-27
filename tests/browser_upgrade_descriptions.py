"""Upgrade shows every description set in Admin, complete and once. Synthetic plans only."""
from playwright.sync_api import sync_playwright

from browser_runtime_r43 import ORIGIN, browser_path
from browser_ui_audit_wave1 import route_request, shot

SHORT = 'Krátky popis úrovne'
LONG = 'Podrobný popis úrovne, ktorý musí byť vidieť celý bez skrátenia. ' * 4 + 'KONIEC'
CASES = {'short': (SHORT, ''), 'long': ('', LONG), 'both': (SHORT, LONG), 'same': (SHORT, SHORT), 'none': ('', '')}


def check(browser, width):
    context = browser.new_context(viewport={'width': width, 'height': 844}, service_workers='block')
    context.route('**/*', route_request)
    page, errors = context.new_page(), []
    page.on('pageerror', lambda e: errors.append(str(e)))
    page.goto(ORIGIN + '/?lang=sk', wait_until='networkidle')
    page.wait_for_function('window.wave1&&wave1.state.ui')
    page.evaluate("document.querySelector('#bootSplash')?.remove();document.querySelector('#appShell').hidden=false")
    seen = 0
    for case, (short, long) in CASES.items():
        for locked in (False, True):
            page.evaluate("""([short,long,locked])=>{const s=wave1.state;s.feed={...(s.feed||{}),account:{status:'active',plan:'rookie',email:'a@example.test'}};
              for(const id of ['pro','elite','legend','goat'])Object.assign(s.ui.plans[id]??={},{enabled:true,short_description:short,description:long,note:''});
              document.querySelector('#upgradeDialog').close();wave1.showUpgradePrompt('elite','Synthetic',locked);}""", [short, long, locked])
            page.wait_for_function("document.querySelector('#upgradeDialog').open")
            cards = page.locator('#upgradeDialog .upgrade-tier-card').evaluate_all("""n=>n.map(c=>[...c.querySelectorAll('.upgrade-tier-copy span,.upgrade-tier-description')]
              .map(e=>({text:e.textContent.trim(),complete:e.scrollHeight<=e.clientHeight+1&&e.scrollWidth<=e.clientWidth+1,size:parseFloat(getComputedStyle(e).fontSize)})))""")
            assert len(cards) == 4, (width, case, len(cards))
            expected = list(dict.fromkeys(t for t in (short, long) if t))
            for card in cards:
                assert [d['text'] for d in card] == expected, (width, case, locked, card)
                assert all(d['complete'] and d['size'] >= 12 for d in card), (width, case, locked, card)
                seen += 1
            assert page.locator('#upgradeDialog').evaluate('n=>{n.scrollLeft=99;return n.scrollLeft}') == 0
            # Plan buttons stay as they were: one action on every card.
            assert page.locator('#upgradeDialog .upgrade-tier-card > .upgrade-tier-cta').count() == 4
        if case == 'both':
            page.wait_for_timeout(300)
            shot(page, 'upgrade-both', width)
    assert not errors, errors
    context.close()
    print('PASS upgrade descriptions', width, seen, 'cards')


if __name__ == '__main__':
    with sync_playwright() as pw:
        chromium = pw.chromium.launch(executable_path=browser_path())
        for size in (360, 390, 768, 1280, 1440):
            check(chromium, size)
        chromium.close()
