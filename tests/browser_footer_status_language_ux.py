"""Real Chromium coverage for the service-footer layout and language control."""
from pathlib import Path
import os
import re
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


def check_footer(page, width):
    page.evaluate("""() => {
      const h=accountsFooterHarness,s=h.state;
      document.getElementById('appShell').hidden=false;
      document.getElementById('routePanel').hidden=true;
      document.body.classList.remove('blinq-admin');
      document.body.classList.add('blinq-home');
      s.route='predictions';s.feed={...s.feed,model:{version:'7.3.6'},
                                  match_status_updated_at:new Date(Date.now()-60000).toISOString()};
      h.renderSystemFooterStatus();h.updateLanguageLinks();
    }""")
    footer = page.locator("footer.site-footer")
    status = footer.locator("#footerSystemStatus")
    language = footer.locator("#footerLocale" if width <= 900 else "#footerLanguages")
    expect(status).to_be_visible()
    expect(footer.locator("#footerHealthLabel")).to_contain_text("ONLINE")
    expect(footer.locator("#footerFeedUpdate")).to_have_text(re.compile(r"Aktualizácia \d{2}:\d{2}"))
    expect(language).to_be_visible()
    left, right = status.bounding_box(), language.bounding_box()
    assert left["x"]+left["width"] < right["x"], (width,left,right)
    assert left["y"] < right["y"]+right["height"] and right["y"] < left["y"]+left["height"], (width,left,right)
    assert footer.locator(".footer-right").evaluate("(el) => getComputedStyle(el).borderInlineStartWidth") == "1px"
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1")
    if width <= 900:
        expect(footer.locator("#footerLanguages")).to_be_hidden()
        expect(language).to_have_accessible_name("Jazyk")
        language.focus()
        page.keyboard.press("Tab")
        page.keyboard.press("Shift+Tab")
        expect(language).to_be_focused()
        focus_style = language.evaluate("""node => {
          const s=getComputedStyle(node);return [node.matches(':focus-visible'),s.outlineWidth,
            s.boxShadow,s.borderTopColor];
        }""")
        assert focus_style == [True, "2px", "none", "rgba(0, 0, 0, 0)"], focus_style
    else:
        expect(footer.locator("#footerLocale")).to_be_hidden()
    screenshot(footer, f"footer-{width}.png")
    page.evaluate("""() => {
        const h=accountsFooterHarness;
        h.state.feed.match_status_updated_at=new Date(Date.now()-31*60000).toISOString();
        h.renderSystemFooterStatus();
    }""")
    expect(footer.locator("#footerHealthLabel")).to_contain_text("DELAY")
    expect(status).to_have_class(re.compile("is-delayed"))
    if width <= 900:
        language.select_option("en")
    else:
        language.locator('[data-lang="en"]').click()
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
                check_footer(page, width)
                assert not errors, (width, errors)
                page.close()
        finally:
            browser.close()


if __name__ == "__main__":
    main()
