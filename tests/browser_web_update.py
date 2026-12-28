"""Simulate deployments while the installed web client stays open. No external traffic."""
import os
import re
import sys
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import Error, expect, sync_playwright
from browser_runtime_r43 import WEB, browser_path


def check_layout(browser):
    """Use the real index DOM and stylesheet cascade, without running app/auth code."""
    original = (WEB / 'index.html').read_text(encoding='utf-8')
    html = re.sub(r'<script\b[^>]*>.*?</script\s*>', '', original, flags=re.I | re.S)
    output = os.getenv('BLINQ_UPDATE_SCREENSHOTS')
    evidence = Path(output) if output else None
    if evidence:
        evidence.mkdir(parents=True, exist_ok=True)
    failures = []
    cases = [(360, 800, True, 0), (390, 844, True, 0),
             (1280, 900, False, 0)]
    if browser.browser_type.name == 'chromium':
        cases.append((390, 844, True, 24))
    for width, height, mobile, safe_area in cases:
        context = browser.new_context(
            viewport={'width': width, 'height': height},
            is_mobile=mobile, has_touch=mobile, service_workers='block',
        )
        page = context.new_page()
        if safe_area:
            cdp = context.new_cdp_session(page)
            try:
                cdp.send('Emulation.setSafeAreaInsetsOverride', {
                    'insets': {'bottom': safe_area}
                })
            except Error as exc:
                # The ordinary mobile/desktop geometry cases are mandatory even
                # on old Chromium versions lacking this experimental CDP method.
                if 'wasn\'t found' not in str(exc) and 'Method not found' not in str(exc):
                    raise
                print('Safe-area emulation unavailable in this Chromium version')
                context.close()
                continue
        current = 'a' * 40

        def serve(route):
            parsed = urlsplit(route.request.url)
            if parsed.hostname != 'blinq.test':
                return route.abort()
            if parsed.path == '/':
                return route.fulfill(content_type='text/html', body=html.replace(
                    '</body>', '<script defer src="/blinq-install.js?deploy=aaaaaaaaaaaa"></script></body>',
                ))
            if parsed.path == '/deployment.json':
                return route.fulfill(json={'git_sha': current})
            target = (WEB / parsed.path.lstrip('/')).resolve()
            if WEB.resolve() not in target.parents or not target.is_file():
                return route.fulfill(status=404, body='fixture asset unavailable')
            return route.fulfill(path=target)

        page.route('**/*', serve)
        page.clock.install()
        page.goto('https://blinq.test/?lang=sk#predictions')
        page.evaluate("""() => {
            document.querySelector('#bootSplash')?.remove();
            document.querySelector('#appShell').hidden = false;
            document.body.classList.add('bqm-enabled');
            const input = document.createElement('input');
            input.id = 'update-fixture-edit';
            input.value = 'unsubmitted edit';
            document.querySelector('#appShell').append(input);
        }""")
        nav = page.locator('#mobileTabs')
        bar = page.locator('#appShell > .blinq-update')
        current = 'b' * 40
        page.clock.fast_forward(900000)
        expect(bar).to_be_visible()
        assert page.locator('#update-fixture-edit').input_value() == 'unsubmitted edit'
        assert nav.is_visible() == mobile, (width, safe_area)
        # Measure the resting place, not a frame of the short entrance.
        bar.evaluate('n => Promise.all(n.getAnimations().map(a => a.finished))')
        assert bar.evaluate('n => n.scrollWidth <= n.clientWidth'), width
        assert bar.locator('button').evaluate_all('n => n.every(b => b.offsetHeight >= 44 && b.offsetWidth >= 44)')
        geometry = page.evaluate("""() => {
            const bar = document.querySelector('#appShell > .blinq-update').getBoundingClientRect();
            const nav = document.querySelector('#mobileTabs').getBoundingClientRect();
            return {bar: bar.toJSON(), nav: nav.toJSON(), width: innerWidth, height: innerHeight,
                    tabClear: nav.top - bar.bottom};
        }""")
        print(f'{width}x{height}, inset={safe_area}: {geometry}')
        if evidence:
            page.screenshot(path=evidence / f'update-{width}-inset-{safe_area}.png')
        if mobile and geometry['tabClear'] < 8 - 1:
            failures.append((width, safe_area, 'overlap/gap', geometry['tabClear']))
        if not mobile and abs(height - geometry['bar']['bottom'] - 16) > 1:
            failures.append((width, safe_area, 'desktop offset', geometry['bar']['bottom']))
        if geometry['bar']['left'] < 0 or geometry['bar']['right'] > width:
            failures.append((width, safe_area, 'horizontal overflow', geometry['bar']))
        if safe_area and abs(geometry['height'] - geometry['bar']['bottom'] - (80 + safe_area)) > 1:
            failures.append((width, safe_area, 'safe-area clearance', geometry['bar']))
        context.close()
    assert not failures, failures


def main():
    current = 'a' * 40
    checks = []

    def serve(route):
        path = urlsplit(route.request.url).path
        if path == '/deployment.json':
            checks.append(route.request.url)
            return route.fulfill(json={'git_sha': current})
        if path == '/blinq-install.js':
            return route.fulfill(path=WEB / 'blinq-install.js', content_type='application/javascript')
        if path == '/':
            return route.fulfill(content_type='text/html', body=f'''<!doctype html>
                <meta charset="utf-8"><div id="appShell"><input></div>
                <dialog id="authDialog"><div class="auth-card"></div></dialog>
                <script defer src="/blinq-install.js?deploy={current[:12]}"></script>''')
        route.abort()

    with sync_playwright() as pw:
        browser = (pw.webkit.launch() if '--webkit' in sys.argv else
                   pw.chromium.launch(executable_path=browser_path()))
        page = browser.new_page(service_workers='block')
        page.route('**/*', serve)
        page.set_default_timeout(5000)
        page.add_init_script("""window.reads = 0;
            const parse = Response.prototype.json;
            Response.prototype.json = async function() {
              const data = await parse.call(this);
              window.reads++;
              return data;
            };""")
        page.clock.install()
        url = 'https://blinq.test/?lang=sk#predictions'
        page.goto(url)
        assert not checks
        page.locator('input').fill('keep')
        bar = page.locator('#appShell .blinq-update')
        page.clock.fast_forward(900000)
        page.wait_for_function("window.reads > 0")
        expect(bar).to_have_count(0)
        current = 'b' * 40
        page.clock.fast_forward(900000)
        expect(bar).to_contain_text('Nová verzia')
        expect(page.locator('input')).to_have_value('keep')
        page.evaluate("dispatchEvent(new Event('online'))")
        assert len(checks) == 2
        bar.get_by_role('button', name='Neskôr').click()
        page.clock.fast_forward(900000)
        page.wait_for_function("window.reads >= 3")
        expect(bar).to_have_count(0)
        current = 'c' * 40
        page.clock.fast_forward(61000)
        page.evaluate("document.dispatchEvent(new Event('visibilitychange'))")
        expect(bar).to_be_visible()
        page.evaluate("localStorage.setItem('test', 'retained')")
        with page.expect_navigation():
            bar.get_by_role('button', name='Aktualizovať').click()
        assert page.url == url
        assert page.evaluate("localStorage.getItem('test')") == 'retained'
        assert current[:12] in page.locator('script').get_attribute('src')
        page.clock.fast_forward(900000)
        expect(bar).to_have_count(0)
        page.wait_for_function("window.reads === 1")
        expect(bar).to_have_count(0)
        page.close()
        check_layout(browser)
        browser.close()


if __name__ == '__main__':
    main()
