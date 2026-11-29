"""Offline Chromium checks for login sizing, localized menus and pinch zoom.

All URLs use the existing deterministic web fixture; no accounts or live APIs
are read or changed. Run with BLINQ_BROWSER pointing to Chromium when needed.
"""
from __future__ import annotations

import os
from pathlib import Path
from urllib.parse import urlparse

from playwright.sync_api import sync_playwright

from browser_runtime_r43 import WEB, ORIGIN, static_route, browser_path


def route_request(route):
    if urlparse(route.request.url).path == "/app.js":
        source = (WEB / "app.js").read_text(encoding="utf-8")
        marker = "  boot();"
        assert source.count(marker) == 1
        source = source.replace(marker, "  window.uiQualityTest={auth};\n" + marker)
        route.fulfill(content_type="application/javascript", body=source)
    else:
        static_route(route)


def screenshot(page, name):
    if not os.getenv("BLINQ_SCREENSHOTS"):
        return
    destination = Path(os.environ["BLINQ_SCREENSHOTS"])
    destination.mkdir(parents=True, exist_ok=True)
    page.screenshot(path=str(destination / name), full_page=True)


def check_login(page, width, height, locale):
    for mode in ("login", "signup", "reset"):
        page.evaluate("mode => uiQualityTest.auth(mode)", mode)
        page.locator("#authDialog").evaluate("node => node.scrollTo(0, 0)")
        report = page.evaluate("""() => {
          const rect = node => {
            const r = node.getBoundingClientRect();
            return {left:r.left, right:r.right, top:r.top, bottom:r.bottom, height:r.height, width:r.width};
          };
          const visible = node => !node.hidden && node.getClientRects().length > 0;
          const input = document.querySelector('#authEmail');
          const dialog = document.querySelector('#authDialog');
          const card = document.querySelector('.auth-card');
          const controls = [...document.querySelectorAll('#authPasswordToggle, .auth-links button, #authLanguages a')]
            .filter(visible).map(node => ({id:node.id || node.textContent, ...rect(node), font:parseFloat(getComputedStyle(node).fontSize)}));
          return {dialog:rect(dialog), card:rect(card),
            inputFont:parseFloat(getComputedStyle(input).fontSize),
            labelFont:parseFloat(getComputedStyle(document.querySelector('#emailLabel')).fontSize),
            controls, overflow:document.documentElement.scrollWidth-innerWidth,
            dialogOverflow:dialog.scrollWidth-dialog.clientWidth,
            consentFont:parseFloat(getComputedStyle(document.querySelector('#authLegalConsentLabel')).fontSize)};
        }""")
        assert report["overflow"] <= 1, (width, height, locale, mode, report)
        assert report["dialogOverflow"] <= 1, (width, height, locale, mode, report)
        assert report["card"]["left"] >= -1 and report["card"]["right"] <= width + 1, report
        # Tall signup forms must remain reachable from their first field when
        # the phone is in landscape or when the keyboard reduces available height.
        assert report["card"]["top"] >= report["dialog"]["top"] - 1, report
        assert report["inputFont"] >= 16 and report["labelFont"] >= 14, report
        assert all(c["height"] >= 44 and c["width"] >= 44 and c["font"] >= 14 for c in report["controls"]), report
        if mode == "signup":
            assert report["consentFont"] >= 14, report
            assert page.locator("#authLegalConsent").is_visible()
        page.locator("#authSubmit").scroll_into_view_if_needed()
        assert page.locator("#authSubmit").is_visible()
        page.locator("#authLanguages a").last.scroll_into_view_if_needed()
        assert page.locator("#authLanguages a").last.is_visible()
        if mode == "login" and width in (390, 1440):
            page.locator("#authDialog").evaluate("node => node.scrollTo(0, 0)")
            screenshot(page, f"auth-readable-{width}-{locale}.png")
    print(f"PASS login targets and reachable forms: {width}x{height}/{locale}", flush=True)


def check_menu(page, width, locale):
    labels = {
        "sk": ("Domov", "Predikcie", "Môj účet", "Jazyk", "Zavrieť menu", "Viac", "← Môj účet"),
        "cz": ("Domů", "Predikce", "Můj účet", "Jazyk", "Zavřít menu", "Více", "← Můj účet"),
        "en": ("Home", "Predictions", "My account", "Language", "Close menu", "More", "← My account"),
    }[locale]
    home, predictions, account, language, close, more, back = labels
    page.evaluate("""() => {
      document.querySelector('#bootSplash')?.remove();
      document.querySelector('#cookieConsent')?.remove();
      document.querySelectorAll('dialog[open]').forEach(node => node.close());
      document.querySelector('#appShell').hidden=false;
      for (const id of ['profileShell','profileButton','profileAccountLink','headerLogoutButton']) {
        const node=document.getElementById(id); if(node) node.hidden=false;
      }
    }""")
    page.wait_for_function("document.body.classList.contains('bqm-unified-menu')")
    page.locator(".header-top > .brand").click()
    menu = page.locator("#bqm-dialog")
    assert menu.get_by_role("button", name=home, exact=True).is_visible()
    assert menu.get_by_role("button", name=predictions + " ›", exact=True).is_visible()
    assert menu.get_by_role("button", name=account, exact=True).is_visible()
    menu.get_by_role("button", name=close, exact=True).click()
    page.locator("#profileButton").click()
    menu.get_by_role("button", name=language, exact=True).click()
    assert menu.get_by_role("button", name="SK", exact=True).is_visible()
    menu.get_by_role("button", name=back, exact=True).click()
    assert page.locator("#bqm-account-panel").is_visible()
    if locale == "en":
        assert "Môj účet" not in menu.inner_text()
        assert "Odhlásiť sa" not in menu.inner_text()
    menu.get_by_role("button", name=close, exact=True).click()
    if width <= 900:
        assert page.locator("#bqm-more span").inner_text() == more
    print(f"PASS localized menu and account navigation: {width}/{locale}", flush=True)


def main():
    with sync_playwright() as pw:
        executable = os.getenv("BLINQ_BROWSER") or browser_path()
        browser = pw.chromium.launch(headless=True, executable_path=executable) if executable else pw.chromium.launch(headless=True)
        try:
            cases = [(320, 568, "sk"), (390, 844, "en"), (568, 320, "cz"), (1440, 900, "en")]
            for width, height, locale in cases:
                context = browser.new_context(viewport={"width": width, "height": height}, is_mobile=width <= 900, has_touch=width <= 900)
                page = context.new_page()
                errors = []
                page.on("pageerror", lambda error, errors=errors: errors.append(str(error)))
                page.route("**/*", route_request)
                page.goto(f"{ORIGIN}/index.html?lang={locale}", wait_until="networkidle")
                page.wait_for_function("window.uiQualityTest")
                check_login(page, width, height, locale)
                check_menu(page, width, locale)
                client = context.new_cdp_session(page)
                client.send("Emulation.setPageScaleFactor", {"pageScaleFactor": 2})
                page.wait_for_function("visualViewport.scale > 1.9")
                page.wait_for_timeout(60)
                state = page.evaluate("""() => ({
                  mobile: document.body.classList.contains('blinq-mobile-layout'),
                  keyboard: document.body.classList.contains('blinq-mobile-keyboard-open'),
                  nav: getComputedStyle(document.querySelector('#mobileTabs')).display
                })""")
                assert state["mobile"] == (width <= 900) and not state["keyboard"], (width, state)
                if width <= 900:
                    assert state["nav"] != "none", (width, state)
                assert not errors, (width, locale, errors)
                context.close()
        finally:
            browser.close()
    print("BlinQ UI accessibility regressions: PASS")


if __name__ == "__main__":
    main()
