"""Offline Chromium regression: a running membership is extended or raised, never exchanged for a lower level."""
from urllib.parse import urlparse
from playwright.sync_api import sync_playwright
from browser_runtime_r43 import WEB, ORIGIN, static_route, browser_path


def route_request(route):
    if urlparse(route.request.url).path == "/app.js":
        source = (WEB / "app.js").read_text(encoding="utf-8")
        assert source.count("  boot();") == 1
        route.fulfill(content_type="application/javascript", body=source.replace(
            "  boot();", "  window.H={state,openAccountDialog,renderAccountModal,renderPlanCardsForAccount};\n  boot();"))
    else:
        static_route(route)


CARDS = """([account,view]) => {
  const s=H.state,host=document.getElementById('accountDialogContent');
  s.feed.account={email:'player@example.com',email_verified:true,...account};
  for(const id of ['rookie','pro','elite','legend','goat'])Object.assign(s.ui.plans[id],{url:'https://example.com/'+id,invite_only:false,enabled:true});
  host.innerHTML=view==='page'?H.renderPlanCardsForAccount():H.renderAccountModal();
  host.querySelectorAll('[data-account-pane]').forEach(p=>{p.hidden=p.dataset.accountPane!=='plans';});
  const dialog=document.getElementById('accountDialog');if(!dialog.open)dialog.showModal();
  return Object.fromEntries([...host.querySelectorAll('.account-modal-plan,.membership-card')].map(card=>[
    [...card.classList].find(name=>/^plan-/.test(name)).slice(5),
    {href:card.querySelector('a')?.getAttribute('href')||'',text:card.textContent,
     wide:card.scrollWidth>card.clientWidth+1}]));
}"""


def main():
    with sync_playwright() as play:
        browser = play.chromium.launch(executable_path=browser_path(), args=["--no-sandbox"])
        for width in (320, 390, 768, 1280):
            page = browser.new_page(viewport={"width": width, "height": 900})
            page.route("**/*", route_request)
            page.goto(ORIGIN + "/index.html?lang=sk", wait_until="networkidle")
            page.wait_for_function("window.H && H.state.ui")
            page.evaluate("""() => {document.querySelector('#bootSplash')?.remove();document.querySelector('#cookieConsent')?.remove();
              document.querySelectorAll('dialog[open]').forEach(d=>d.close());document.getElementById('appShell').hidden=false;}""")
            until = page.evaluate("new Date(Date.now()+23*864e5+18e5).toISOString()")
            for view in ("dialog", "page"):
                gold = page.evaluate(CARDS, [{"plan": "elite", "status": "active", "expires_at": until}, view])
                assert not gold["rookie"]["href"] and not gold["pro"]["href"], gold
                assert "Až po skončení" in gold["pro"]["text"] and "Až po skončení" in gold["rookie"]["text"], gold
                assert gold["elite"]["href"].endswith("/elite") and "Predĺžiť členstvo" in gold["elite"]["text"], gold
                assert "Zostáva" in gold["elite"]["text"] and "23" in gold["elite"]["text"], gold
                assert gold["legend"]["href"].endswith("/legend") and gold["goat"]["href"].endswith("/goat"), gold
                if view == "dialog":
                    assert not any(card["wide"] for card in gold.values()), (width, gold)
                    assert page.locator(".account-term-bar b").count() == 1
                # Nothing to extend without an end; every paid level opens again after the end.
                life = page.evaluate(CARDS, [{"plan": "elite", "status": "lifetime"}, view])
                assert not life["elite"]["href"] and "AKTUÁLNY" in life["elite"]["text"] and not life["pro"]["href"], life
                ended = page.evaluate(CARDS, [{"plan": "elite", "status": "expired"}, view])
                assert ended["pro"]["href"].endswith("/pro") and ended["elite"]["href"].endswith("/elite"), ended
            # Four sections; the profile fits a phone without scrolling and holds password and sign-out.
            for status, text in (("trial", "Aktívny"), ("active", "Aktívny"), ("expired", "Bez aktívneho prístupu")):
                page.evaluate(CARDS, [{"plan": "rookie", "status": status}, "dialog"])
                assert page.locator(".ap-level span").inner_text().strip() == text, status
            page.evaluate("document.getElementById('accountDialog').close();H.state.feed.account.status='active';H.openAccountDialog()")
            assert page.locator("#accountModalPassword").is_visible() and page.locator("#accountModalSignOut").is_visible()
            size = page.evaluate("(d=>[d.scrollHeight-d.clientHeight,d.scrollWidth-d.clientWidth])(document.querySelector('#accountDialog'))")
            assert size[1] <= 1 and (width < 390 or size[0] <= 1), (width, size)
            tabs = page.locator("[data-account-tab]")
            page.locator("#accountTab-profile").press("ArrowRight")
            assert page.locator("#accountPane-plans").is_visible() and not page.locator("#accountPane-profile").is_visible()
            assert page.locator("[data-account-pane]:visible").count() == 1 and tabs.count() >= 3
            page.evaluate("H.openAccountDialog()")
            assert page.locator("#accountPane-plans").is_visible(), "a repaint keeps the open section"
            page.close()
            print("PASS membership levels at", width)
        browser.close()


if __name__ == "__main__":
    main()
