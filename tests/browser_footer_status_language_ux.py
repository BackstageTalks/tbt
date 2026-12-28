"""Real Chromium coverage for the service-footer layout and language control."""
from pathlib import Path
import os
import re
import sys
from urllib.parse import urlparse

from playwright.sync_api import expect, sync_playwright

from browser_runtime_r43 import ORIGIN, WEB, browser_path, static_route


def route_request(route):
    if urlparse(route.request.url).path != "/app.js":
        return static_route(route)
    source = (WEB / "app.js").read_text(encoding="utf-8")
    marker = "  boot();"
    assert source.count(marker) == 1
    route.fulfill(content_type="application/javascript", body=source.replace(
        marker, "  window.accountsFooterHarness={state,renderSystemFooterStatus,updateLanguageLinks};\n" + marker,
    ))


def screenshot(locator, filename):
    output = os.getenv("BLINQ_SCREENSHOTS")
    if output:
        folder = Path(output)
        folder.mkdir(parents=True, exist_ok=True)
        locator.screenshot(path=str(folder / filename))


def check_footer(page, width, status_only=False):
    page.evaluate("""() => {
      const h=accountsFooterHarness,s=h.state;
      document.getElementById('appShell').hidden=false;
      document.getElementById('routePanel').hidden=true;
      document.body.classList.remove('blinq-admin');
      document.body.classList.add('blinq-home');
      s.route='predictions';s.feed={...s.feed,model:{version:'v7.3.6'},
                                  match_status_updated_at:new Date(Date.now()-60000).toISOString()};
      h.renderSystemFooterStatus();h.updateLanguageLinks();
    }""")
    footer = page.locator("footer.site-footer")
    status = footer.locator("#footerSystemStatus")
    language = footer.locator("#footerLocale")
    face = footer.locator(".footer-locale .footer-control-face")
    install = footer.locator("[data-blinq-install]")
    expect(status).to_be_visible()
    expect(footer.locator("#footerHealthLabel")).to_have_text("BlinQ v7.3.6")
    expect(footer.locator("#footerSystemDot")).to_have_accessible_name("Údaje sú aktuálne")
    expect(footer.locator("#footerFeedUpdate")).to_have_text(re.compile(r"Aktualizácia \d{2}:\d{2}"))
    # Recreate the previous label using the identical fixture/layout, then restore
    # the actual new runtime output. Capture both mobile and desktop evidence.
    page.evaluate("""() => { document.getElementById('footerHealthLabel').textContent += ' ONLINE'; }""")
    screenshot(footer, f"footer-status-{width}-before.png")
    page.evaluate("accountsFooterHarness.renderSystemFooterStatus()")
    expect(footer.locator("#footerHealthLabel")).to_have_text("BlinQ v7.3.6")
    screenshot(footer, f"footer-status-{width}-after.png")
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1")
    if status_only:
        page.evaluate("""() => {
          const h=accountsFooterHarness;
          h.state.feed.match_status_updated_at=new Date(Date.now()-31*60000).toISOString();
          h.renderSystemFooterStatus();
        }""")
        expect(footer.locator("#footerHealthLabel")).to_have_text("BlinQ v7.3.6 DELAY")
        expect(status).to_have_class(re.compile("is-delayed"))
        print(f"PASS compact footer status at {width}px")
        return
    # #2019: compact "SK ▾" picker at every width; the full name stays in the native select.
    expect(face).to_be_visible()
    expect(face).to_have_text("SK")
    expect(footer.locator("#footerLanguages")).to_be_hidden()
    expect(language).to_have_accessible_name("Jazyk")
    assert language.evaluate("el => el.selectedOptions[0].textContent") == "Slovenčina"
    expect(install).to_be_hidden()
    left, right = status.bounding_box(), face.bounding_box()
    picker = footer.locator(".footer-locale").bounding_box()
    assert picker["height"] >= 44 and picker["width"] >= 44, picker
    edge_without_install = right["x"] + right["width"]
    if width <= 900:
        # Phone: status row on top, controls row below, no vertical divider.
        assert left["y"] + left["height"] <= right["y"], (width, left, right)
        assert footer.locator(".footer-right").evaluate("(el) => getComputedStyle(el).borderInlineStartWidth") == "0px"
    else:
        assert left["x"]+left["width"] < right["x"], (width,left,right)
        assert left["y"] < right["y"]+right["height"] and right["y"] < left["y"]+left["height"], (width,left,right)
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1")
    screenshot(footer, f"footer-{width}-no-install.png")
    # Install offered by the browser: same rules as blinq-install.js (fixture prompt).
    page.evaluate("""() => { const e=new Event('beforeinstallprompt',{cancelable:true});
      e.prompt=()=>Promise.resolve({outcome:'dismissed'}); window.dispatchEvent(e); }""")
    expect(install).to_be_visible()
    expect(install).to_have_accessible_name("Nainštalovať BlinQ")
    assert install.locator("svg").count() == 1
    box, inst_face = install.bounding_box(), install.locator(".footer-control-face").bounding_box()
    right = face.bounding_box()
    assert box["height"] >= 44, box
    assert abs(inst_face["height"] - right["height"]) <= 1, (inst_face, right)
    assert abs(inst_face["y"] - right["y"]) <= 1, (inst_face, right)
    assert inst_face["x"] + inst_face["width"] <= right["x"], (inst_face, right)
    assert abs(right["x"] + right["width"] - edge_without_install) <= 1, "language must keep its edge"
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1")
    screenshot(footer, f"footer-{width}-install.png")
    # Long translation wraps cleanly instead of shrinking the touch area or overflowing.
    page.evaluate("""() => document.querySelector('footer [data-blinq-install-label]').textContent=
      'Nainštalovať aplikáciu BlinQ do tohto zariadenia teraz'""")
    assert install.bounding_box()["height"] >= 44
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1")
    assert page.evaluate("""() => { const f=document.querySelector('footer.site-footer').getBoundingClientRect();
      return [...document.querySelectorAll('footer .footer-control-face')].every(n => {
        const r=n.getBoundingClientRect(); return r.left >= f.left-1 && r.right <= f.right+1; }); }""")
    page.evaluate("""() => document.querySelector('footer [data-blinq-install-label]').textContent='Nainštalovať BlinQ'""")
    if width <= 900:
        language.focus()
        page.keyboard.press("Tab")
        page.keyboard.press("Shift+Tab")
        expect(language).to_be_focused()
        focus_style = face.evaluate("node => getComputedStyle(node).outlineWidth")
        assert focus_style == "2px", focus_style
    # The installed app shows no install control and leaves no gap.
    page.evaluate("window.dispatchEvent(new Event('appinstalled'))")
    expect(install).to_be_hidden()
    right = face.bounding_box()
    assert abs(right["x"] + right["width"] - edge_without_install) <= 1
    page.evaluate("""() => {
        const h=accountsFooterHarness;
        h.state.feed.match_status_updated_at=new Date(Date.now()-31*60000).toISOString();
        h.renderSystemFooterStatus();
    }""")
    expect(footer.locator("#footerHealthLabel")).to_contain_text("DELAY")
    expect(status).to_have_class(re.compile("is-delayed"))
    language.select_option("en")
    expect(page).to_have_url(re.compile(r"\?lang=en#predictions$"))
    print(f"PASS grouped footer, update source, language switch and focus at {width}px")


def main():
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True, executable_path=os.getenv("BLINQ_BROWSER") or browser_path())
        try:
            for width in (320, 390, 1440):
                page = browser.new_page(viewport={"width": width, "height": 900})
                errors = []
                page.on("pageerror", lambda error: errors.append(str(error)))
                page.route("**/*", route_request)
                page.goto(ORIGIN + "/index.html?lang=sk", wait_until="networkidle")
                page.wait_for_function("window.accountsFooterHarness && accountsFooterHarness.state.ui")
                page.evaluate("""() => {
                  document.querySelector('#bootSplash')?.remove();
                  document.querySelector('#cookieConsent')?.remove();
                  document.querySelectorAll('dialog[open]').forEach(dialog=>dialog.close());
                }""")
                check_footer(page, width, status_only='--status-only' in sys.argv)
                assert not errors, (width, errors)
                page.close()
        finally:
            browser.close()


if __name__ == "__main__":
    main()
