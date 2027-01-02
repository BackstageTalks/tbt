"""The upgrade hint never outlives the page or the button it belongs to."""
import os
from urllib.parse import urlparse
from playwright.sync_api import sync_playwright
from browser_runtime_r43 import ORIGIN, WEB, browser_path, static_route
def rr(route):
    if urlparse(route.request.url).path!="/app.js": return static_route(route)
    s=(WEB/"app.js").read_text(); route.fulfill(content_type="application/javascript",body=s.replace("  boot();","  window.H={state,setRoute};\n  boot();"))
with sync_playwright() as pw:
    b=pw.chromium.launch(executable_path=browser_path())
    p=b.new_page(viewport=dict(width=1345,height=900)); p.route("**/*",rr)
    p.goto(ORIGIN+"/index.html?lang=sk",wait_until="networkidle"); p.wait_for_function("window.H&&H.state.ui")
    p.evaluate("""()=>{document.querySelector('#bootSplash')?.remove();document.querySelector('#cookieConsent')?.remove();document.querySelector('#authDialog')?.close();
      document.querySelector('#appShell').hidden=false;H.state.route='predictions';
      const x=document.createElement('button');x.id='lockProbe';x.textContent='VIAC ES';x.dataset.upgradePlan='elite';x.dataset.upgradeSection='VIAC ES';
      x.style.cssText='position:fixed;left:300px;top:300px;z-index:9999;width:120px;height:30px';document.body.append(x)}""")
    hidden=lambda: p.evaluate("document.querySelector('#accessHint').hidden")
    def shown(): p.wait_for_function("!document.querySelector('#accessHint').hidden",timeout=3000)
    p.click('#lockProbe'); shown(); assert p.inner_text('#accessHintText')=='Upgrade pre plný prístup k VIAC ES'
    p.hover('#accessHintTitle'); p.evaluate("H.setRoute('tt')"); assert hidden(),'stays after a sport change'
    p.mouse.move(900,700); p.click('#lockProbe'); shown(); p.hover('#accessHintTitle'); p.mouse.move(900,700)
    p.wait_for_function("document.querySelector('#accessHint').hidden",timeout=3500)
    for w in (1345,390,320):
        p.set_viewport_size(dict(width=w,height=900)); p.mouse.move(5,890)
        p.evaluate("document.querySelector('#lockProbe').style.left='40px'"); p.click('#lockProbe'); shown()
        if os.environ.get('BLINQ_SHOTS'): p.screenshot(path=f"{os.environ['BLINQ_SHOTS']}/hint-{w}.png")
        apart=p.evaluate("""()=>{const r=q=>document.querySelector(q).getBoundingClientRect(),x=r('#accessHintClose'),h=r('#accessHint');
          return x.right<=h.right+1&&x.left>=h.left&&['#accessHintTitle','#accessHintUpgrade'].every(q=>{const b=r(q);return b.right<=x.left+1||b.top>=x.bottom-1})}""")
        assert apart,(w,'close button overlaps'); p.click('#accessHintClose'); assert hidden(),(w,'x does not close')
        p.wait_for_timeout(450); p.mouse.move(5,890); assert hidden(),(w,'reopened')
    p.set_viewport_size(dict(width=1345,height=900))
    p.hover('#lockProbe'); shown(); p.evaluate("document.querySelector('#lockProbe').remove()"); p.mouse.move(905,705); p.mouse.move(20,20); p.wait_for_timeout(100); assert hidden(),'stays after its button is gone'
    b.close()
print("PASS")
