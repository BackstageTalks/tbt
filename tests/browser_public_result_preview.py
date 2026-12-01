"""Public sign-in preview, tested offline in the normal Chromium entry point."""
from __future__ import annotations

import json
import os
from pathlib import Path
from urllib.parse import urlparse

from playwright.sync_api import expect, sync_playwright

from browser_runtime_r43 import ORIGIN, WEB, browser_path, static_route

EXPECTED = {
    "sk": "Pozrieť ukážku", "cz": "Zobrazit ukázku", "en": "View an example",
    "de": "Beispiel ansehen", "pl": "Zobacz przykład", "hu": "Példa megtekintése",
}
# Synthetic and deliberately unpublishable; supplied only to the intercepted test response.
SAMPLE = {
    "schema": 1, "visibility": "reviewed-public-history",
    "match": "TEST ONLY — Player A / Player B",
    "selection": "TEST ONLY — Selected side",
    "explanation": "TEST ONLY — Archived reason exercises layout without a live pick.",
    "result": "won", "issuedAt": "2025-01-03T08:00:00Z",
    "scheduledAt": "2025-01-03T12:00:00Z", "settledAt": "2025-01-03T15:00:00Z",
    "publicationUrl": "https://example.test/fixture-issued",
    "settlementUrl": "https://example.test/fixture-settled",
}
SCRIPT_NULL = '<script id="publicPreviewFixture" type="application/json">null</script>'


def main() -> None:
    with sync_playwright() as pw:
        cases = [(1440, 900, "sk"), (1440, 900, "en"),
                 (320, 568, "sk"), (390, 844, "sk"), (568, 320, "cz"),
                 (390, 844, "de"), (390, 844, "pl"), (390, 844, "hu")]
        for width, height, lang in cases:
            browser = pw.chromium.launch(
                headless=True, executable_path=browser_path(),
                args=["--disable-background-networking", "--disable-dev-shm-usage", "--disable-gpu",
                      "--host-resolver-rules=MAP * ~NOTFOUND"],
            )
            try:
                context = browser.new_context(
                    viewport={"width": width, "height": height}, is_mobile=width < 700,
                    has_touch=width < 700, service_workers="block",
                )
                calls, errors = [], []
                test_fixture = None
                def route_request(route):
                    calls.append(route.request.url)
                    query = urlparse(route.request.url)
                    if query.netloc != urlparse(ORIGIN).netloc:
                        route.abort()
                    elif query.path == "/" and test_fixture is not None:
                        source = (WEB / "index.html").read_text(encoding="utf-8")
                        assert source.count(SCRIPT_NULL) == 1
                        injected = SCRIPT_NULL.replace(">null</script>", ">" + json.dumps(test_fixture) + "</script>")
                        route.fulfill(content_type="text/html; charset=utf-8", body=source.replace(SCRIPT_NULL, injected))
                    else:
                        static_route(route)
                context.route("**/*", route_request)
                page = context.new_page()
                page.on("pageerror", lambda exc: errors.append(str(exc)))
                page.goto(f"{ORIGIN}/?lang={lang}", wait_until="networkidle")
                auth = page.locator("#authDialog")
                trigger = auth.get_by_role("button", name=EXPECTED[lang], exact=True)
                preview = page.locator("#publicPreviewDialog")
                close = preview.get_by_role("button")
                expect(auth).to_be_visible()
                expect(page.locator("#publicPreviewOpen")).to_be_hidden()
                expect(preview).to_be_hidden()
                assert not any("locales/public-result-preview.json" in url for url in calls)
                if lang == "sk" and os.getenv("BLINQ_SCREENSHOTS"):
                    folder = Path(os.environ["BLINQ_SCREENSHOTS"])
                    folder.mkdir(parents=True, exist_ok=True)
                    page.screenshot(path=folder / f"no-public-fixture-{width}.png")

                if width == 320 and lang == "sk":
                    for invalid in (
                        {**SAMPLE, "settledAt": "2099-01-03T15:00:00Z"},
                        {**SAMPLE, "settledAt": "2025-01-03T01:00:00Z"},
                        {**SAMPLE, "publicationUrl": "https://t.me/c/123/9"},
                        {**SAMPLE, "publicationUrl": "https://example.test/preview?private=1"},
                        {**SAMPLE, "explanation": ""},
                    ):
                        test_fixture = invalid
                        page.reload(wait_until="networkidle")
                        expect(auth).to_be_visible()
                        expect(page.locator("#publicPreviewOpen")).to_be_hidden()
                        expect(preview).to_be_hidden()
                    assert not any("locales/public-result-preview.json" in url for url in calls)
                test_fixture = SAMPLE
                page.reload(wait_until="networkidle")
                expect(auth).to_be_visible()
                expect(trigger).to_be_visible()
                expect(preview).to_be_hidden()
                assert trigger.bounding_box()["height"] >= 44
                request_count = len(calls)

                trigger.focus()
                page.keyboard.press("Enter")
                expect(preview).to_be_visible()
                expect(close).to_be_focused()
                assert page.evaluate("document.getElementById('appShell').hidden")
                assert auth.evaluate("node => node.open")
                assert preview.locator("article").count() == 1
                assert preview.get_by_role("heading").count() == 1
                expect(preview.locator("time")).to_have_attribute("datetime", SAMPLE["scheduledAt"])
                expect(preview.locator("#publicPreviewPublication")).to_have_attribute("href", SAMPLE["publicationUrl"])
                expect(preview.locator("#publicPreviewSettlement")).to_have_attribute("href", SAMPLE["settlementUrl"])
                expect(preview.locator("#publicPreviewSelection")).to_have_text(SAMPLE["selection"])
                expect(preview.locator("#publicPreviewExplanation")).to_have_text(SAMPLE["explanation"])
                assert "BlinQ" in preview.locator("#publicPreviewNote").inner_text()
                assert SAMPLE["match"] in preview.inner_text()
                for _ in range(4):
                    page.keyboard.press("Tab")
                    assert not auth.evaluate("node => node.contains(document.activeElement)")
                dimensions = preview.evaluate("""node => {
                  const r = node.getBoundingClientRect();
                  return { left:r.left, top:r.top, right:r.right, bottom:r.bottom,
                    overflow:node.scrollWidth-node.clientWidth, vw:innerWidth, vh:innerHeight };
                }""")
                assert dimensions["overflow"] <= 1, dimensions
                assert 0 <= dimensions["left"] < dimensions["right"] <= dimensions["vw"] + 1, dimensions
                assert 0 <= dimensions["top"] < dimensions["bottom"] <= dimensions["vh"] + 1, dimensions
                assert close.bounding_box()["height"] >= 44
                page.keyboard.press("Escape")
                expect(preview).to_be_hidden()
                expect(auth).to_be_visible()
                expect(trigger).to_be_focused()
                # Neither opening/closing nor the native keyboard navigation make requests.
                assert len(calls) == request_count, calls[request_count:]
                trigger.click()
                close.click()
                expect(preview).to_be_hidden()
                expect(trigger).to_be_focused()
                trigger.click()
                page.mouse.click(2, 2)
                expect(preview).to_be_hidden()
                expect(trigger).to_be_focused()

                # The underlying password and separate sign-up/reset flows still operate.
                page.locator("#authPassword").fill("local-fixture")
                page.locator("#authPasswordToggle").click()
                expect(page.locator("#authPassword")).to_have_attribute("type", "text")
                page.locator("#authPasswordToggle").click()
                expect(page.locator("#authPassword")).to_have_attribute("type", "password")
                page.locator("#switchSignup").click()
                expect(auth).to_have_attribute("data-mode", "signup")
                expect(page.locator("#publicPreviewOpen")).to_be_hidden()
                page.locator("#switchSignup").click()
                page.locator("#switchReset").click()
                expect(auth).to_have_attribute("data-mode", "reset")
                expect(page.locator("#publicPreviewOpen")).to_be_hidden()
                page.locator("#switchSignup").click()
                expect(trigger).to_be_visible()
                assert not errors, errors
                print(f"PASS historical result preview at {width}x{height} / {lang}", flush=True)
                context.close()
            finally:
                browser.close()


if __name__ == "__main__":
    main()
