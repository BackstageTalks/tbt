"""Simulate deployments while the installed web client stays open. No external traffic."""
import sys
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright
from browser_runtime_r43 import WEB, browser_path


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
        browser.close()


if __name__ == '__main__':
    main()
