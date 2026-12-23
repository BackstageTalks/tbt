"""Startup is one BlinQ logo: it rests, then the ball bounces off the ground, the strings and lands on the "i"."""
import os
from urllib.parse import urlparse
from playwright.sync_api import sync_playwright
from browser_runtime_r43 import ORIGIN, WEB, static_route, browser_path


def route_request(route):
    if urlparse(route.request.url).path == '/app.js':  # keep the startup screen open
        source = (WEB / 'app.js').read_text(encoding='utf-8')
        assert source.count('\n  boot();') == 1
        route.fulfill(content_type='application/javascript', body=source.replace('\n  boot();', '\n'))
    else:
        static_route(route)


STATE = """at => {
  const splash=document.querySelector('#bootSplash'),all=splash.getAnimations({subtree:true});
  all.forEach(a=>{a.pause();a.currentTime=at;});
  const mid=q=>{const r=splash.querySelector(q).getBoundingClientRect();return [r.x+r.width/2,r.y+r.height/2];};
  const logo=splash.querySelector('.boot-logo').getBoundingClientRect(),ball=mid('.boot-ball-spin circle'),k=900/logo.width;
  return {left:logo.left,right:logo.right,x:(ball[0]-logo.left)*k,y:(ball[1]-logo.top)*k,screenX:ball[0],
    waveX:mid('.boot-wave ellipse')[0],wave:Number(getComputedStyle(splash.querySelector('.boot-wave ellipse')).opacity),
    ball:Number(getComputedStyle(splash.querySelector('.boot-ball-y')).opacity),count:all.length,text:splash.innerText.trim()};
}"""


def main():
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True, executable_path=os.getenv('BLINQ_BROWSER') or browser_path())
        for width in (320, 390, 768, 1440):
            page = browser.new_page(viewport=dict(width=width, height=844))
            page.route('**/*', route_request)
            page.goto(ORIGIN + '/index.html?lang=sk', wait_until='networkidle')
            at = lambda ms: page.evaluate(STATE, ms)
            near = lambda s, x, y: abs(s['x'] - x) < 14 and abs(s['y'] - y) < 14
            for ms in (0, 1950, 4500):  # the whole logo, two seconds of rest
                state = at(ms)
                assert near(state, 372, 84) and state['ball'] == 1 and state['text'] == '', (width, ms, state)
                assert state['left'] >= 0 and state['right'] <= width, (width, state)
            ground = at(3050)
            assert ground['screenX'] < width and abs(ground['screenX'] - ground['waveX']) < 6, (width, ground)
            assert at(3200)['wave'] > .7 and at(2900)['wave'] == 0, width
            assert near(at(3648), 733, 135), (width, at(3648))
            assert near(at(4149), 372, 84), (width, at(4149))
            assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
            page.close()
            print('PASS', width)
        page = browser.new_page(viewport=dict(width=390, height=844), reduced_motion='reduce')
        page.route('**/*', route_request)
        page.goto(ORIGIN + '/index.html?lang=sk', wait_until='networkidle')
        state = page.evaluate(STATE, 0)
        assert state['count'] == 0 and abs(state['x'] - 372) < 3 and abs(state['y'] - 84) < 3 and state['ball'] == 1, state
        print('PASS reduced motion')
        browser.close()


if __name__ == '__main__':
    main()
