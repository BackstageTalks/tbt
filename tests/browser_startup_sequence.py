"""Startup is one BlinQ logo: the ball bounces off the ground and the strings and covers
its imprint above the "i", rests there and repeats after seven seconds."""
import os
from base64 import b64encode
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
  const mark=mid('.boot-mark circle');
  return {mark:[Math.round((mark[0]-logo.left)*k),Math.round((mark[1]-logo.top)*k)],left:logo.left,right:logo.right,x:(ball[0]-logo.left)*k,y:(ball[1]-logo.top)*k,screenX:ball[0],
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
            state = at(0)  # the first picture: the logo with only an imprint of the ball
            assert state['ball'] == 0 and state['text'] == '' and state['mark'] == [372, 84], (width, state)
            assert state['left'] >= 0 and state['right'] <= width, (width, state)
            ground = at(405)
            assert ground['ball'] == 1 and ground['screenX'] < width and abs(ground['screenX'] - ground['waveX']) < 6, (width, ground)
            assert at(300)['wave'] == 0 and .2 < at(506)['wave'] <= .5, width
            assert at(756)['y'] < -215 and at(1488)['y'] < -125, width  # high, natural arcs
            assert near(at(1147), 733, 135), (width, at(1147))
            for ms in (1794, 2050, 6700):  # the ball covers the imprint and rests there
                assert near(at(ms), 372, 84) and at(ms)['ball'] == 1, (width, ms, at(ms))
            assert at(7000 + 405)['screenX'] == ground['screenX'], width  # repeats after seven seconds
            assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
            # A browser tab looks like the installed app: the same logo size on phones and one plain colour.
            size = page.evaluate("()=>{const r=document.querySelector('.boot-logo').getBoundingClientRect();return [r.width,r.x+r.width/2-innerWidth/2,r.y+r.height/2-innerHeight/2];}")
            assert [round(v, 1) for v in size] == [235 if width <= 760 else 340, 0, 0], (width, size)
            look = page.evaluate("()=>{const s=document.querySelector('#bootSplash'),c=getComputedStyle(s);return [c.backgroundColor,c.backgroundImage,getComputedStyle(s,'::before').display,getComputedStyle(s,'::after').display];}")
            assert look == ['rgb(3, 19, 20)', 'none', 'none', 'none'], (width, look)
            page.close()
            print('PASS', width)
        page = browser.new_page(viewport=dict(width=390, height=844), reduced_motion='reduce')
        page.route('**/*', route_request)
        page.goto(ORIGIN + '/index.html?lang=sk', wait_until='networkidle')
        state = page.evaluate(STATE, 0)
        assert state['count'] == 0 and abs(state['x'] - 372) < 3 and abs(state['y'] - 84) < 3 and state['ball'] == 1, state
        print('PASS reduced motion')
        # The installed phone app takes over from Android's startup screen: same size, place and colour.
        page = browser.new_page(viewport=dict(width=408, height=815))
        page.route('**/*', route_request)
        css = (WEB / 'blinq-app.css').read_text(encoding='utf-8')
        # Headless Chromium cannot be an installed app, so its styles are served to the plain page.
        page.route('**/blinq-app.css*', lambda route: route.fulfill(
            content_type='text/css', body=css.replace('(display-mode:standalone)', '(display-mode:browser)')))
        page.goto(ORIGIN + '/index.html?lang=sk', wait_until='networkidle')
        seam = page.evaluate("""()=>{const r=document.querySelector('.boot-logo').getBoundingClientRect();
          return [r.width,r.x+r.width/2,r.y+r.height/2-innerHeight/2];}""")
        assert seam == [235, 204, 3.5], seam
        page.evaluate("document.querySelector('.boot-logo').style.visibility='hidden'")
        colours = page.evaluate("""async png=>{const i=new Image();i.src='data:image/png;base64,'+png;await i.decode();
          const c=document.createElement('canvas');c.width=i.width;c.height=i.height;const x=c.getContext('2d');x.drawImage(i,0,0);
          return [...new Set(new Uint32Array(x.getImageData(0,0,i.width,i.height).data.buffer))].map(v=>[v&255,v>>8&255,v>>16&255]);}""",
                                b64encode(page.screenshot()).decode())
        assert colours == [[3, 19, 20]], ('the startup background is not plain', colours[:5])
        assert 'top:50vh;top:var(--boot-center,50lvh)' in css  # headless Chromium has no toolbar, so the unit itself is checked
        print('PASS installed phone', seam)
        # Chrome lays the first frames out 56 px shorter. From the second start on, the logo is in its final place at once.
        def standalone(route):
            route.fulfill(content_type='application/javascript', body=(WEB / 'boot-start.js').read_text(encoding='utf-8')
                          .replace('(display-mode:standalone)', '(display-mode:browser)'))
        page.route('**/boot-start.js*', standalone)
        logo = "()=>{const r=document.querySelector('.boot-logo').getBoundingClientRect();return r.y+r.height/2;}"
        page.reload(wait_until='networkidle')
        page.wait_for_function("localStorage.getItem('blinq.boot.height')")
        final = page.evaluate(logo)
        page.set_viewport_size(dict(width=408, height=815 - 56))
        page.evaluate("localStorage.setItem('blinq.boot.height',JSON.stringify({shape:screen.width+'x'+screen.height,height:815}))")
        page.add_init_script("Object.defineProperty(screen,'height',{value:900});")
        page.evaluate("localStorage.setItem('blinq.boot.height',JSON.stringify({shape:screen.width+'x900',height:815}))")
        page.reload(wait_until='commit')
        page.wait_for_selector('.boot-logo')
        page.wait_for_function("getComputedStyle(document.querySelector('.boot-logo')).position==='absolute'")
        first = page.evaluate(logo)
        page.set_viewport_size(dict(width=408, height=815))
        page.wait_for_timeout(100)
        assert first == final == page.evaluate(logo), (first, final, page.evaluate(logo))
        print('PASS no jump', first)
        # The real boot may finish sooner; the first ball still lands, only its flight is quicker.
        page = browser.new_page(viewport=dict(width=1440, height=900))
        page.route('**/*', static_route)
        page.goto(ORIGIN + '/index.html?lang=sk', wait_until='commit')
        landed = page.wait_for_function("""()=>{const s=document.querySelector('#bootSplash.is-done');
          return s&&s.querySelector('.boot-ball-x').getAnimations()[0].currentTime;}""", timeout=20000).json_value()
        assert landed >= 1790, landed
        page.wait_for_selector('#bootSplash', state='detached')
        print('PASS first ball lands', round(landed))
        browser.close()


if __name__ == '__main__':
    main()
