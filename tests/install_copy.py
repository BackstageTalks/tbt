"""Run from repository root with Playwright and Chromium. Optional baseline JS path."""
import sys
from pathlib import Path
from playwright.sync_api import sync_playwright


def check(browser, source, before):
    for device, ua in [('android','Android'),('ios','iPhone'),('computer','Desktop')]:
        size = (1348, 820) if device == 'computer' else (390, 844)
        page = browser.new_page(user_agent=ua, viewport=dict(zip(('width','height'),size)),
                                service_workers='block')
        def local(route):
            if route.request.resource_type == 'document':
                route.fulfill(content_type='text/html', body="""<!doctype html>
                <meta charset=utf-8><body id="blinqPremium" style="background:#06231e;color:white;font-family:Arial;display:grid;place-items:center;min-height:96vh">
                <div data-blinq-app class="blinq-app-auth" style="width:min(440px,92vw);box-sizing:border-box"></div>""")
            elif route.request.url.endswith('/assets/app/qr.svg'):
                route.fulfill(path='web/assets/app/qr.svg')
            else:
                route.abort()
        page.route('**/*',local)
        titles = set()
        for lang in ('sk','cz','en','de','pl','hu'):
            page.goto('https://example.invalid/?lang='+lang)
            page.add_style_tag(path='web/blinq-unified-skin.css')
            page.add_script_tag(path=source)
            titles.add(page.locator('h3').inner_text())
            page.locator('[data-app-device='+device+']').click(timeout=1500)
            steps = page.locator('li').all_inner_texts()
            assert len(steps)==(2 if device=='computer' else 3), (device,lang,steps)
            guide = page.locator('.blinq-app-guide').inner_text()
            if before and device != 'ios':
                assert 'Chrome' in guide
            if not before:
                assert not any(t.endswith('.') for t in steps)
                assert 'Chrome' not in guide and 'Edge' not in guide
            if device=='ios':
                assert 'Safari' in guide and '16.4' in guide
            if device=='android':
                assert page.locator('a').get_attribute('href').endswith('.apk')
            if lang=='sk' and device!='ios' and len(sys.argv)>1:
                stage = 'before' if before else 'after'
                page.screenshot(path=f'Claude/log/2786-{device}-{stage}.png')
            if device=='computer':
                page.locator('[data-app-device=android]').click()
                assert page.locator('img').get_attribute('src')=='/assets/app/qr.svg'
        assert len(titles)==6, titles
        page.close()


if __name__=='__main__':
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        if len(sys.argv)>1:
            check(browser, sys.argv[1], True)
        check(browser, 'web/blinq-install.js', False)
        browser.close()
