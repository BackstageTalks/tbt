"""Local Android-shaped Chromium checks; native Android/WebAPK is tested on-device."""
from __future__ import annotations

import json
import mimetypes
import os
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread

from playwright.sync_api import expect, sync_playwright

from browser_runtime_r43 import WEB, browser_path, static_route


class Site(SimpleHTTPRequestHandler):
    config = json.loads((WEB / "staticwebapp.config.json").read_text(encoding="utf-8"))
    extensions_map = {**mimetypes.types_map, ".webp": "image/webp", **config["mimeTypes"]}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(WEB), **kwargs)

    def end_headers(self):
        headers = dict(self.config["globalHeaders"])
        if self.path.split("?", 1)[0] in ("/manifest.webmanifest", "/manifest-android.webmanifest"):
            headers.update(next(rule["headers"] for rule in self.config["routes"]
                                if rule["route"] == self.path.split("?", 1)[0]))
        for name, value in headers.items():
            self.send_header(name, value)
        super().end_headers()

    def log_message(self, *_):
        pass


def open_site(browser, device, url, *, stub_install=False, standalone=False):
    context = browser.new_context(**device)
    context.route("https://**", lambda route: route.abort())
    context.route("**/api/**", static_route)
    if stub_install:
        context.add_init_script("""
        window.installFixture = { calls: 0 };
        window.addEventListener('beforeinstallprompt', event => {
          if (event.isTrusted) {
            event.preventDefault();
            event.stopImmediatePropagation();
          }
        });
        window.installFixture.fire = (shouldReject=false) => {
          const event = new Event('beforeinstallprompt', { cancelable:true });
          event.prompt = () => {
            window.installFixture.calls++;
            window.installFixture.userActivated = navigator.userActivation.isActive;
            return shouldReject ? Promise.reject(new Error('Fixture failure')) :
                Promise.resolve({ outcome: 'dismissed' });
          };
          return !window.dispatchEvent(event);
        };
        """)
    if standalone:
        context.add_init_script("""
        const match = window.matchMedia.bind(window);
        window.matchMedia = query => query === '(display-mode: standalone)' ?
          { matches: true, addEventListener() {} } : match(query);
        """)
    page = context.new_page()
    page.goto(url, wait_until="load")
    return context, page


def main():
    http = ThreadingHTTPServer(("127.0.0.1", 0), Site)
    thread = Thread(target=http.serve_forever, daemon=True)
    thread.start()
    origin = f"http://127.0.0.1:{http.server_port}"
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(headless=True, executable_path=os.getenv("BLINQ_BROWSER") or browser_path())
            try:
                pixel = pw.devices["Pixel 7"]
                context, page = open_site(browser, pixel, origin + "/")
                cdp = context.new_cdp_session(page)
                manifest = cdp.send("Page.getAppManifest")
                assert not manifest["errors"], manifest["errors"]
                assert manifest["url"] == origin + "/manifest-android.webmanifest"
                # Headless/incognito browser promotion eligibility is not
                # Android Chrome's menu-install flow; validate the shipped app
                # requirements, not the runner profile's promotion policy.
                assert page.evaluate("window.isSecureContext")
                data = json.loads(manifest["data"])
                assert data["theme_color"] == data["background_color"] == "#031314"
                assert data["name"].strip() and data["short_name"].strip()
                assert not data.get("prefer_related_applications", False)
                assert (data["id"], data["start_url"], data["scope"], data["display"]) == (
                    "/", "/#predictions", "/", "standalone"
                )
                # Launcher sizes are iQ; the 512 px one is the startup screen with the BlinQ logo.
                panel_sizes = (16, 24, 32, 48, 64)
                panel_icons = [{
                    "src": f"/assets/BlinQ-app-icon-{n}.png?v=iq-round-1",
                    "sizes": f"{n}x{n}",
                    "type": "image/png",
                    "purpose": "any",
                } for n in panel_sizes]
                assert data["icons"] == [{
                    "src": "/assets/BlinQ-app-icon-192.webp?v=iq-round-1",
                    "sizes": "192x192",
                    "type": "image/webp",
                    "purpose": "any",
                }] + panel_icons + [{
                    "src": "/assets/BlinQ-android-start-512.png?v=1",
                    "sizes": "512x512",
                    "type": "image/png",
                    "purpose": "any",
                }], data["icons"]
                # Computers read their own list: the same app, iQ at every size.
                desktop_context, desktop_page = open_site(browser, {"viewport": {"width": 1280, "height": 800}}, origin + "/")
                desktop = desktop_context.new_cdp_session(desktop_page).send("Page.getAppManifest")
                assert desktop["url"] == origin + "/manifest.webmanifest" and not desktop["errors"], desktop
                other = json.loads(desktop["data"])
                assert {k: v for k, v in other.items() if k != "icons"} == {k: v for k, v in data.items() if k != "icons"}
                assert other["icons"][:-1] == data["icons"][:-1]
                assert all("/BlinQ-app-icon" in icon["src"] for icon in other["icons"])
                desktop_context.close()
                # A phone with "Desktop site" on hides the word Android.
                hidden = {**pixel, "user_agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/143.0.0.0 Safari/537.36"}
                hidden_context, hidden_page = open_site(browser, hidden, origin + "/")
                assert hidden_page.locator('link[rel="manifest"]').get_attribute("href") == "/manifest-android.webmanifest"
                hidden_context.close()
                # A Linux computer with a touch screen stays on the computer manifest.
                laptop = {"viewport": {"width": 1280, "height": 800}, "screen": {"width": 1280, "height": 800},
                          "has_touch": True, "user_agent": hidden["user_agent"]}
                laptop_context, laptop_page = open_site(browser, laptop, origin + "/")
                assert laptop_page.locator('link[rel="manifest"]').get_attribute("href") == "/manifest.webmanifest"
                laptop_context.close()
                icon_response = context.request.get(origin + data["icons"][0]["src"])
                assert icon_response.ok, icon_response.status
                assert icon_response.headers["content-type"].split(";", 1)[0] == "image/webp"
                icon_bytes = icon_response.body()
                assert icon_bytes[:4] == b"RIFF" and icon_bytes[8:12] == b"WEBP"
                sizes = page.evaluate("""async paths => {
                  return Promise.all(paths.map(async path => {
                    const image = new Image();
                    image.src = path;
                    await image.decode();
                    return [image.naturalWidth, image.naturalHeight];
                  }));
                }""", [item["src"] for item in data["icons"]])
                assert sizes == [[192, 192]] + [[n, n] for n in panel_sizes] + [[512, 512]], sizes
                response = context.request.get(manifest["url"])
                assert response.headers["content-type"] == "application/manifest+json"
                assert "no-store" in response.headers["cache-control"]
                page.goto(origin + data["start_url"])
                expect(page.locator("#authDialog")).to_be_visible()
                context.close()
                print("PASS Chromium manifest, real decoded icons, and same-origin app launch entry")

                titles = {"sk": "BlinQ ako appka", "cz": "BlinQ jako aplikace", "en": "BlinQ as an app",
                          "de": "BlinQ als App", "pl": "BlinQ jako aplikacja", "hu": "BlinQ alkalmazásként"}
                desktop = {"viewport": {"width": 1280, "height": 900}}
                iphone = pw.devices["iPhone 13"]
                iphone = {k: v for k, v in iphone.items() if k != "default_browser_type"}
                for locale, title in titles.items():
                    # Android offers our own app, never the browser's install prompt.
                    context, page = open_site(browser, pixel, f"{origin}/?lang={locale}", stub_install=True)
                    card = page.locator("#authDialog [data-blinq-app]")
                    expect(card.get_by_role("heading")).to_have_text(title)
                    assert page.evaluate("installFixture.fire()")
                    expect(card.locator(".is-here")).to_have_attribute("data-app-device", "android")
                    expect(card.locator(".blinq-app-guide")).to_be_hidden()
                    for button in card.locator("[data-app-device]").all():
                        assert button.bounding_box()["height"] >= 44
                    card.locator(".is-here").click()
                    window, below = page.locator("#authDialog .auth-card").bounding_box(), card.bounding_box()
                    assert window["y"] + window["height"] <= below["y"], "the choice must stay under the sign-in window"
                    link = card.locator("a.blinq-app-action")
                    apk = context.request.get(origin + link.get_attribute("href"))
                    assert apk.ok and apk.body()[:2] == b"PK" and link.get_attribute("download") == "BlinQ.apk"
                    assert apk.headers["content-type"] == "application/vnd.android.package-archive"
                    expect(card.locator("li")).to_have_count(3)
                    assert page.evaluate("installFixture.calls") == 0
                    card.locator("[data-app-device=ios]").click()
                    expect(card.locator("img")).to_be_visible()
                    assert card.locator("img").evaluate("async i => { await i.decode(); return i.naturalWidth > 0; }")
                    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1")
                    card.locator("[data-app-device=ios]").click()
                    expect(card.locator(".blinq-app-guide")).to_be_hidden()
                    assert page.evaluate("Notification.permission") == "default"
                    assert page.evaluate("caches.keys().then(keys => keys.length)") == 0
                    context.close()

                    context, page = open_site(browser, iphone, f"{origin}/?lang={locale}")
                    page.locator("#authDialog .is-here[data-app-device=ios]").click()
                    window, below = page.locator("#authDialog .auth-card").bounding_box(), page.locator("#authDialog [data-blinq-app]").bounding_box()
                    assert window["y"] + window["height"] <= below["y"]
                    expect(page.locator("#authDialog .blinq-app-guide li")).to_have_count(3)
                    context.close()
                    print(f"PASS choice by device on phones, {locale}")

                context, page = open_site(browser, desktop, origin, stub_install=True)
                card = page.locator("#authDialog [data-blinq-app]")
                card.locator(".is-here[data-app-device=computer]").click()
                expect(card.locator("li")).to_have_count(2)      # no prompt from the browser yet
                for call in (1, 2):
                    assert page.evaluate("fail => installFixture.fire(fail)", call == 2)
                    card.locator("button.blinq-app-action").click()
                    expect(card.locator("li")).to_have_count(2)
                    assert page.evaluate("installFixture.calls === %d && installFixture.userActivated" % call)
                page.evaluate("window.dispatchEvent(new Event('appinstalled'))")
                expect(card).to_be_hidden()
                expect(page.locator("footer [data-blinq-install]")).to_have_attribute("hidden", "")
                context.close()
                print("PASS computer install prompt, dismissed, failed and completed")

                context, page = open_site(browser, pixel, origin, stub_install=True, standalone=True)
                assert not page.evaluate("installFixture.fire()")
                expect(page.locator("#authDialog [data-blinq-app]")).to_be_hidden()
                context.close()
                print("PASS nothing is offered in the installed app")
            finally:
                browser.close()
    finally:
        http.shutdown()
        http.server_close()
        thread.join(timeout=5)


if __name__ == "__main__":
    main()
