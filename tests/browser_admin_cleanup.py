"""Admin cleanup of 22 Dec 2026: one icon row, accounts by 20, collapsed banners, reload after a deployment."""
import os
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
from urllib.parse import urlparse

from playwright.sync_api import sync_playwright
import browser_runtime_r43 as runtime
from split_admin import split_admin

SHOTS = os.getenv("BLINQ_SHOTS")
OPEN = """tab => {
    const s=adminFix.state;
    s.feed={...s.feed,account:{is_admin:true,plan:'admin',role:'admin',status:'active'}};
    s.adminUsers=Array.from({length:45},(_,i)=>({id:'u'+i,email:`user${String(i).padStart(2,'0')}@example.test`,plan:i<5?'goat':'rookie',status:'active'}));
    s.adminUsersPage=0;s.adminUserFilters=null;s.adminTab=tab;s.uiStorageAvailable=false;
    s.adminInsights=[];s.adminInfoResults=[];s.adminLiveResults=[];s.adminHistoryRetention={info:0,comeback:0,set2:0};
    document.getElementById('appShell').hidden=false;
    adminFix.setRoute('admin');
}"""


def open_page(browser, width, stale=False):
    page = browser.new_page(viewport={"width": width, "height": 900})
    loads = []

    def route(req):
        path = urlparse(req.request.url).path
        if path == "/app.js":
            loads.append(path)
            source = (runtime.WEB / "app.js").read_text(encoding="utf-8")
            req.fulfill(content_type="application/javascript", body=source.replace(
                "  boot();", "  window.adminFix={state,setRoute}; boot();"))
        elif path == "/admin-panel.js" and stale:
            source = (runtime.WEB / "admin-panel.js").read_text(encoding="utf-8")
            head, tail = source.rsplit("adminVersion='", 1)
            req.fulfill(content_type="application/javascript", body=head + "adminVersion='newer" + tail)
        else:
            runtime.static_route(req)

    page.route("**/*", route)
    page.goto(runtime.ORIGIN + "/index.html?lang=sk", wait_until="networkidle")
    page.wait_for_function("window.adminFix && adminFix.state.ui")
    return page, loads


def shot(page, name):
    if SHOTS:
        page.screenshot(path=f"{SHOTS}/{name}.png", full_page=True)


def check(browser, width):
    page, _ = open_page(browser, width)
    page.evaluate("document.getElementById('authDialog')?.close()")
    page.evaluate(OPEN, "accounts")
    rows = page.locator(".admin-simple-user-row:not([hidden])")
    page.wait_for_selector("#adminUserPager:not([hidden])")
    assert rows.count() == 20 and page.locator("#adminUserPager span").inner_text() == "1–20 z 45"
    icons = page.evaluate("[...document.querySelectorAll('#ttNavLink,#ttNotifyButton')].filter(n=>n.offsetWidth).length")
    assert icons == 1, (width, icons)
    shot(page, f"accounts-{width}")
    following, previous = (page.locator(f'[data-admin-users-page="{step}"]') for step in (1, -1))
    assert previous.is_disabled()
    following.click()
    following.click()
    assert rows.count() == 5 and following.is_disabled()
    page.locator("#adminUserSearch").fill("user0")  # a new filter starts from the first page
    assert rows.count() == 10 and not page.locator("#adminUserPager").is_visible()
    page.evaluate(OPEN, "banners")
    panels = page.locator("details.admin-banner-device-panel")
    field = page.locator('[data-simple-banner-field="desktop_text_x"]')
    assert panels.count() == 2 and not field.is_visible()
    shot(page, f"banners-{width}")
    page.locator('[data-admin-banner-device="desktop"]').click()
    assert field.is_visible() and not page.locator('[data-simple-banner-field="mobile_text_x"]').is_visible()
    field.fill("7")
    field.press("Tab")
    page.wait_for_timeout(200)
    assert page.locator('[data-simple-banner-field="desktop_text_x"]').is_visible(), "an edit must not close the panel"
    assert page.evaluate("document.documentElement.scrollWidth<=innerWidth+1")
    page.close()


def check_reload(browser):
    page, loads = open_page(browser, 1280, stale=True)
    page.evaluate("document.getElementById('authDialog')?.close()")
    page.evaluate(OPEN, "accounts")
    page.wait_for_function("sessionStorage.getItem('blinq.admin.reload')")
    page.wait_for_function("window.adminFix && adminFix.state.ui")
    page.wait_for_load_state("networkidle")
    assert len(loads) == 2, loads
    page.evaluate(OPEN, "accounts")  # still different: offer a retry, never loop
    page.wait_for_selector("#routePanel button:has-text('Skúsiť znova')")
    assert len(loads) == 2, loads
    page.close()


if __name__ == "__main__":
    with TemporaryDirectory() as tmp, sync_playwright() as pw:
        runtime.WEB = shutil.copytree(runtime.WEB, Path(tmp) / "web")
        split_admin(runtime.WEB)
        browser = pw.chromium.launch(headless=True, executable_path=runtime.browser_path())
        for width in (390, 650, 900, 1440):
            check(browser, width)
            print("PASS", width)
        check_reload(browser)
        print("PASS reload after a deployment")
        browser.close()
