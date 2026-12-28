"""Opt-in D3 comparator title, notices and two-line footer Chromium test."""
import os
from pathlib import Path
from urllib.parse import urlparse
from playwright.sync_api import sync_playwright
from browser_runtime_r43 import ORIGIN, WEB, browser_path, static_route

def route_request(route):
    if urlparse(route.request.url).path != "/app.js":
        return static_route(route)
    source=(WEB/"app.js").read_text()
    assert source.count("  boot();")==1
    route.fulfill(content_type="application/javascript",body=source.replace("  boot();",
        "  window.d3Harness={state,renderSystemFooterStatus,updateLanguageLinks,routePresentationMeta,shortSystemNotice};\n  boot();"))

def main():
    out=Path(os.getenv("BLINQ_SCREENSHOTS","/tmp/blinq-track-D/d3-evidence"));out.mkdir(parents=True,exist_ok=True)
    with sync_playwright() as pw:
        browser=pw.chromium.launch(headless=True,executable_path=browser_path())
        for width in (360,390,1280):
            ctx=browser.new_context(viewport={"width":width,"height":920});ctx.route("**/*",route_request)
            page=ctx.new_page();page.goto(ORIGIN+"/index.html?lang=sk",wait_until="networkidle")
            page.wait_for_function("window.d3Harness && d3Harness.state.ui")
            page.evaluate("""() => {
              const t=d3Harness,s=t.state;document.querySelector('#authDialog')?.close();document.querySelector('#bootSplash')?.remove();document.querySelector('#cookieConsent')?.remove();
              document.querySelector('#appShell').hidden=false;
              document.querySelector('#routePanel').hidden=true;
              document.body.classList.remove('blinq-admin');document.body.classList.add('blinq-home');
              s.route='predictions';s.feed={...s.feed,model:{version:'v7.3.6'},match_status_updated_at:new Date(Date.now()-60000).toISOString()};
              s.ui.presentation_flags={};t.renderSystemFooterStatus();t.updateLanguageLinks();
              const e=new Event('beforeinstallprompt',{cancelable:true});e.prompt=()=>Promise.resolve({outcome:'dismissed'});window.dispatchEvent(e);
            }""")
            footer=page.locator("footer.site-footer")
            footer.screenshot(path=str(out/f"d3-{width}-before.png"))
            page.evaluate("""() => {
                const t=d3Harness;t.state.ui.presentation_flags.small_ui_leftovers_v1=true;t.renderSystemFooterStatus();
                if(t.routePresentationMeta('compare')[1]!=='Porovnávač')throw Error('title');
                if(t.shortSystemNotice('Účet bol uložený.')!=='Účet bol uložený')throw Error('notice');
                if(t.shortSystemNotice('Jedna veta. Druhá veta.')!=='Jedna veta. Druhá veta.')throw Error('paragraph altered');
            }""")
            health=footer.locator("#footerHealthLabel").bounding_box()
            update=footer.locator("#footerFeedUpdate").bounding_box()
            install=footer.locator(".footer-install .footer-control-face").bounding_box()
            lang=footer.locator(".footer-locale .footer-control-face").bounding_box()
            assert update["y"]>health["y"]+health["height"],(width,health,update)
            mid=lambda r:r["y"]+r["height"]/2
            assert abs(mid(health)-mid(lang))<=3,(width,health,lang)
            assert abs(mid(install)-mid(lang))<=3,(width,install,lang)
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth+1")
            footer.screenshot(path=str(out/f"d3-{width}-after.png"))
            page.evaluate("""() => {
               document.querySelector('footer [data-blinq-install-label]').textContent='Nainštalovať aplikáciu BlinQ do tohto zariadenia teraz'
            }""")
            assert page.evaluate("""() => {
              const f=document.querySelector('footer.site-footer').getBoundingClientRect();
              return [...document.querySelectorAll('footer .footer-control-face')].every(n=>{const r=n.getBoundingClientRect();return r.left>=f.left-1&&r.right<=f.right+1;});
            }"""),width
            page.evaluate("window.dispatchEvent(new Event('appinstalled'))")
            assert footer.locator("[data-blinq-install]").is_hidden()
            footer.screenshot(path=str(out/f"d3-{width}-no-install.png"))
            print(f"PASS two lines, aligned controls, long label, install hidden: {width}px")
            ctx.close()
        browser.close()
if __name__=="__main__":main()
