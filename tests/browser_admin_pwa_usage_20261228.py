"""Actual render of Admin > Accounts PWA stats, all network fulfilled with synthetic fixtures."""
import os
from pathlib import Path
from urllib.parse import urlparse
from playwright.sync_api import sync_playwright
from browser_runtime_r43 import ORIGIN, WEB, static_route, browser_path

def main():
    out=Path(os.environ.get("BLINQ_SHOTS","/tmp/blinq-appstats-visual"));out.mkdir(parents=True,exist_ok=True)
    stage=os.getenv("PWA_STATS_STAGE","after")
    source=(Path(os.environ["PWA_BASE_APP"]).read_text() if stage=="before" else (WEB/"app.js").read_text())
    def route_request(route):
        path=urlparse(route.request.url).path
        if path=="/app.js":
            hook="  window.pwaHarness={state,renderAdminRoute,wireAdmin};\n  boot();"
            assert source.count("  boot();")==1
            route.fulfill(content_type="application/javascript",body=source.replace("  boot();",hook))
        elif path=="/blinq-app.css" and stage=="before":
            route.fulfill(content_type="text/css",body=Path(os.environ["PWA_BASE_CSS"]).read_text())
        else:static_route(route)
    with sync_playwright() as pw:
        browser=pw.chromium.launch(headless=True,executable_path=browser_path())
        for width in (390,1440):
            page=browser.new_page(viewport={"width":width,"height":1080})
            page.route("**/*",route_request);page.goto(ORIGIN+"/index.html?lang=sk",wait_until="networkidle")
            page.wait_for_function("window.pwaHarness && pwaHarness.state.ui")
            page.evaluate("""() => {
              document.querySelector('#bootSplash')?.remove();document.querySelector('#cookieConsent')?.remove();
              document.querySelectorAll('dialog[open]').forEach(x=>x.close());
              document.querySelector('#appShell').hidden=false;
              const host=document.querySelector('#routePanel');host.hidden=false;
              document.body.classList.remove('blinq-home');document.body.classList.add('blinq-admin');
              const s=pwaHarness.state;s.route='admin';s.adminTab='accounts';
              s.adminUsers=[];s.adminUsersLoading=false;s.adminUsersError='';
              s.adminActivity={items:[],tg_pending:[],settings:{retention_days:90}};
              s.adminPwaUsage={enabled:false,counts:null};
              host.innerHTML=pwaHarness.renderAdminRoute();pwaHarness.wireAdmin();
            }""")
            host=page.locator('.admin-workarea')
            if stage=="before":
                assert page.locator('.admin-pwa-usage').count()==0
                host.screenshot(path=str(out/f"before-{width}.png"))
                page.close();continue
            card=page.locator('.admin-pwa-usage')
            assert card.is_visible() and "Meranie zatiaľ vypnuté" in card.inner_text()
            assert card.locator('article strong').all_inner_texts()==["—"]*12
            card.screenshot(path=str(out/f"disabled-{width}.png"))
            page.evaluate("""() => {BlinqAuth.adminPwaUsage=async()=>({enabled:true,
              counts:{online_5m:17,active_24h:84,active_7d:204,active_30d:310,known_90d:469,new_24h:8,new_7d:24,new_30d:91},
              platform_30d:{android:192,ios:86,desktop:30,other:2},first_observed:'2026-12-01T10:00:00Z',as_of:'2026-12-28T17:00:00Z',retention_days:90});}""")
            card.locator('[data-admin-action="refresh-pwa-usage"]').click()
            page.wait_for_function("document.querySelector('.admin-pwa-usage article strong').textContent==='17'")
            assert card.locator('article strong').all_inner_texts()==['17','84','204','310','469','8','24','91','192','86','30','2']
            card.scroll_into_view_if_needed()
            metrics=card.evaluate("""x=>{const r=x.getBoundingClientRect();const b=x.querySelector('button').getBoundingClientRect();return {width:r.width,outside:r.left<0||r.right>innerWidth+1,overflow:[...x.querySelectorAll('article')].some(a=>a.scrollWidth>a.clientWidth+1),touch:b.height}}""")
            assert not metrics["outside"] and not metrics["overflow"],metrics
            if width<768:assert metrics["touch"]>=44,metrics
            card.screenshot(path=str(out/f"after-card-{width}.png"))
            host.screenshot(path=str(out/f"after-{width}.png"))
            page.evaluate("() => {BlinqAuth.adminPwaUsage=async()=>{throw new Error('synthetic unavailable')};}")
            card.locator('[data-admin-action="refresh-pwa-usage"]').click()
            page.wait_for_function("document.querySelector('.admin-pwa-status').textContent.includes('nedostupné')")
            assert card.locator('article strong').all_inner_texts()==["—"]*12
            print(f"PASS {width}px {metrics}; enabled/disabled/failure, refresh and no overflow")
            page.close()
        browser.close()
if __name__=="__main__":main()
