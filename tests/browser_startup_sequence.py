"""Startup shows the full BlinQ logo first and the flying ball after it, on phone and desktop."""
import os
from playwright.sync_api import sync_playwright
from browser_runtime_r43 import ORIGIN, WEB, static_route, browser_path
from urllib.parse import urlparse


def route_request(route):
    if urlparse(route.request.url).path == '/app.js':  # keep the startup screen open
        source = (WEB / 'app.js').read_text(encoding='utf-8')
        assert source.count('\n  boot();') == 1
        route.fulfill(content_type='application/javascript', body=source.replace('\n  boot();', '\n'))
    else:
        static_route(route)


STATE = """at => {
  const splash=document.querySelector('#bootSplash');
  splash.getAnimations({subtree:true}).filter(a=>/^blinqBoot(Logo|Card)$/.test(a.animationName)).forEach(a=>{a.pause();a.currentTime=at;});
  const see=q=>{const n=splash.querySelector(q),s=getComputedStyle(n),r=n.getBoundingClientRect();
    return {on:s.visibility==='visible'&&Number(s.opacity)>.5,x:r.x+r.width/2,left:r.left,right:r.right,loaded:n.naturalWidth};};
  return {logo:see('.boot-logo'),ball:see('.blinq-loader-media img'),text:see('.blinq-loader-caption'),width:innerWidth};
}"""


def main():
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True, executable_path=os.getenv('BLINQ_BROWSER') or browser_path())
        for width, motion in ((390, 'no-preference'), (1440, 'no-preference'), (390, 'reduce')):
            page = browser.new_page(viewport=dict(width=width, height=844), reduced_motion=motion)
            page.route('**/*', route_request)
            page.goto(ORIGIN + '/index.html?lang=sk', wait_until='networkidle')
            for at, logo, ball in ((0, True, False), (800, True, False), (1000, False, True)):
                state = page.evaluate(STATE, at)
                assert (state['logo']['on'], state['ball']['on']) == (logo, ball), (width, motion, at, state)
                assert state['text']['on'] == ball, (width, motion, at, state)  # no caption under the logo
                for part in ('logo', 'ball'):
                    box = state[part]
                    assert box['loaded'] and box['left'] >= 0 and box['right'] <= width, (width, part, box)
                    assert abs(box['x'] - width / 2) < 2, (width, part, box)
                if os.getenv('BLINQ_SHOTS'):
                    page.wait_for_timeout(700)
                    page.screenshot(path=f"{os.environ['BLINQ_SHOTS']}/start-{width}-{motion}-{at}.png")
            page.close()
            print('PASS', width, motion)
        browser.close()


if __name__ == '__main__':
    main()
