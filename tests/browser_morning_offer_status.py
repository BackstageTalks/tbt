"""Real Chromium presentation check on deterministic authenticated feed fixtures."""
from urllib.parse import urlparse

from playwright.sync_api import sync_playwright
from browser_runtime_r43 import ORIGIN, WEB, browser_path, static_route


def intercept(route):
    if urlparse(route.request.url).path != "/app.js":
        static_route(route)
        return
    script = (WEB / "app.js").read_text(encoding="utf-8")
    assert script.count("  boot();") == 1
    script = script.replace("  boot();", """
  window.morningStatusTest={state,loadFeed,feedVisualSignature,
    prepareFixture: () => {
      document.querySelector('#appShell').hidden=false;
      document.querySelector('#authDialog')?.close();
      document.querySelector('#bootSplash')?.remove();
      document.querySelector('#cookieConsent')?.remove();
      document.body.classList.add('blinq-home');
      document.querySelector('#predictionsView').hidden=false;
      state.route='predictions';
    },
    watch: () => {
      const node=document.querySelector('#dashboardKpis');
      const first=node.firstElementChild;
      const time=document.querySelector('#updatedAt').textContent;
      const load=resultsLoadVersion;
      return () => [node.firstElementChild===first,document.querySelector('#updatedAt').textContent===time,resultsLoadVersion===load];
    }
  };
  boot();""")
    route.fulfill(content_type="application/javascript", body=script)


def main():
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True, executable_path=browser_path())
        for width in (390, 1440):
            context = browser.new_context(viewport={"width": width, "height": 900})
            context.route("**/*", intercept)
            page = context.new_page()
            errors = []
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.goto(ORIGIN + "/index.html?lang=sk", wait_until="networkidle")
            page.wait_for_function("window.morningStatusTest?.state.ui")
            result = page.evaluate("""async () => {
              const t=window.morningStatusTest;
              const feed={schema:1,generated_at:'2026-11-29T13:43:00Z',ready:true,account:{id:'fixture',name:'Fixture',plan:'elite'},
                upcoming:[],results:[],daily_picks:[],top_daily_picks:[],prime_picks:[],value_picks:[],stale:true,
                entitlements:{daily_hub:{daily:{enabled:true,display_state:'active',total:0}}}};
              let preparing=false, failed=false;
              BlinqAuth.feed=async () => {
                if(failed)throw Error('fixture feed error');
                return {...feed,...(preparing ? {morning_offer_preparing:true}: {})};
              };
              t.prepareFixture();
              const empty=document.querySelector('#dailyHubEmpty');
              await t.loadFeed(false);
              const measure=t.watch();
              const baseline=empty.innerText.trim();
              preparing=true;
              await t.loadFeed(false,{skipUnchanged:true});
              const inProgress=empty.innerText.trim();
              const unchanged=measure();
              preparing=false;
              await t.loadFeed(false,{skipUnchanged:true});
              const confirmedEmpty=empty.innerText.trim();
              preparing=true;
              await t.loadFeed(false,{skipUnchanged:true});
              failed=true;
              await t.loadFeed(false,{skipUnchanged:true}).catch(()=>{});
              const afterError=empty.innerText.trim();
              failed=false;
              await t.loadFeed(false,{skipUnchanged:true});
              const afterRecovery=empty.innerText.trim();
              window.dispatchEvent(new Event('offline'));
              return {baseline,inProgress,unchanged,confirmedEmpty,afterError,afterRecovery,offline:empty.innerText.trim(),visible:!empty.hidden};
            }""")
            assert result["visible"], (width, result)
            assert result["inProgress"] == result["afterRecovery"] == "Pripravuje sa", (width, result)
            assert result["baseline"] == result["confirmedEmpty"] == result["afterError"] == result["offline"], (width, result)
            assert result["confirmedEmpty"] != "Pripravuje sa", (width, result)
            assert result["unchanged"] == [True, True, True], (width, result)
            assert not errors, (width, errors)
            context.close()
        browser.close()
    print("BlinQ morning status: PASS in Chromium 390/1440 px")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
