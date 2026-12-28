"""Run with Python Playwright and Chrome, or pass --webkit for WebKit."""
import sys
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread
from playwright.sync_api import sync_playwright, expect

SAFARI = 'Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15 Version/17.0 Mobile/15E148 Safari/604.1'


class Site(SimpleHTTPRequestHandler):
    version = 'one'

    def __init__(self, *args):
        super().__init__(*args, directory='web')

    def log_message(self, *args):
        pass

    def do_GET(self):
        if self.path.split('?')[0] != '/':
            return super().do_GET()
        self.send_response(200)
        self.send_header('Content-Type', 'text/html; charset=utf-8')
        self.send_header('Cache-Control', 'no-store')
        self.end_headers()
        self.wfile.write(f'<main>{self.version}<section data-blinq-app hidden></section></main>'
                         '<script src="/blinq-install.js"></script>'.encode())


def check():
    server = ThreadingHTTPServer(('127.0.0.1', 0), Site)
    Thread(target=server.serve_forever, daemon=True).start()
    url = f'http://127.0.0.1:{server.server_port}/'
    with sync_playwright() as pw:
        browser = pw.webkit.launch() if '--webkit' in sys.argv else pw.chromium.launch(channel='chrome')
        ctx = browser.new_context(user_agent=SAFARI)
        ctx.add_init_script('''window.permissionCalls = 0;
            Notification.requestPermission = async () => { window.permissionCalls++; return "denied"; };''')
        page = ctx.new_page()
        page.goto(url + '?lang=sk#predictions')
        page.locator('[data-app-device=ios].is-here').click()
        expect(page.locator('.blinq-app-guide')).to_contain_text('Zdieľať → Pridať na plochu')
        page.evaluate('navigator.serviceWorker.ready.then(() => true)')
        assert page.evaluate('permissionCalls') == 0
        page.reload()
        expect(page.locator('.blinq-app-guide')).to_be_hidden()
        assert page.evaluate('Notification.permission') == 'default'
        ctx.set_offline(True)
        assert page.reload().status == 503
        expect(page.get_by_text('Si offline')).to_be_visible()
        ctx.set_offline(False)
        page.get_by_text('Skúsiť znova').click()
        expect(page.locator('main')).to_contain_text('one')
        assert page.url.endswith('?lang=sk#predictions')
        Site.version = 'two'
        page.reload()
        expect(page.locator('main')).to_contain_text('two')
        assert page.evaluate('caches.keys()') == []
        tab = browser.new_page(user_agent=SAFARI)
        tab.add_init_script('Object.defineProperty(navigator,"standalone",{value:true})')
        tab.goto(url)
        expect(tab.locator('[data-blinq-app]')).to_be_hidden()
        browser.close()
    server.shutdown()


if __name__ == '__main__':
    check()
