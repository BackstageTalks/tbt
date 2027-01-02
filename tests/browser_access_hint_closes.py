"""The upgrade hint never outlives the page or the button it belongs to."""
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
    p.click('#lockProbe'); shown(); p.hover('#accessHintTitle'); p.evaluate("H.setRoute('tt')"); assert hidden(),'stays after a sport change'
    p.mouse.move(900,700); p.click('#lockProbe'); shown(); p.hover('#accessHintTitle'); p.mouse.move(900,700)
    p.wait_for_function("document.querySelector('#accessHint').hidden",timeout=3500)
    p.hover('#lockProbe'); shown(); p.evaluate("document.querySelector('#lockProbe').remove()"); p.mouse.move(905,705); p.mouse.move(20,20); p.wait_for_timeout(100); assert hidden(),'stays after its button is gone'
    b.close()
print("PASS")
