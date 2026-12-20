"""Offline Chromium check: sign-in progress stays in the button, errors in the message.

Uses the committed web tree and fake Firebase/feed replies; no live services.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
from urllib.parse import urlparse

from playwright.sync_api import sync_playwright

from browser_runtime_r43 import ORIGIN, browser_path, static_route

LABELS = {"sk": ("Prihlasujem…", "Načítavam tvoje predikcie…"), "cz": ("Přihlašuji…", "Načítám tvoje predikce…"),
          "en": ("Signing in…", "Loading your predictions…"), "de": ("Anmeldung läuft…", "Prognosen werden geladen…"),
          "pl": ("Logowanie…", "Wczytuję Twoje prognozy…"), "hu": ("Bejelentkezés…", "Előrejelzések betöltése…")}


def shot(page, name):
    if os.getenv("BLINQ_SCREENSHOTS"):
        page.screenshot(path=str(Path(os.environ["BLINQ_SCREENSHOTS"]) / name))


def check(browser, locale, width):
    held = {}

    def route_request(route):
        url = urlparse(route.request.url)
        if url.hostname == "identitytoolkit.googleapis.com":
            held["identity"] = route
        elif url.path == "/api/v1/feed":
            held["feed"] = route
        else:
            static_route(route)

    page = browser.new_context(viewport={"width": width, "height": 800}).new_page()
    page.route("**/*", route_request)
    page.goto(f"{ORIGIN}/index.html?lang={locale}", wait_until="networkidle")
    page.locator("#cookieEssentialOnly").evaluate("node => node.click()")
    submit, message = page.locator("#authSubmit"), page.locator("#authMessage")
    idle = submit.inner_text()
    page.locator("#authEmail").fill("player@example.com")
    page.locator("#authPassword").fill("local-fixture")
    card = page.locator(".auth-card").bounding_box()
    shot(page, f"{locale}-{width}-1-idle.png")

    def wait_for(key):
        for _ in range(100):
            if key in held:
                return held.pop(key)
            page.wait_for_timeout(50)
        raise AssertionError(f"{locale}: no {key} request")

    def assert_busy(label):
        page.wait_for_function("t => document.querySelector('#authSubmit').innerText === t", arg=label)
        assert message.inner_text() == "" and page.locator("#authProgress").text_content() == label
        assert page.locator("#authPassword").input_value() == "local-fixture"
        assert page.locator(".auth-card").bounding_box() == card, "form must not move"
        lines = page.evaluate("() => document.querySelector('#authSubmit span:last-child').getBoundingClientRect().height")
        assert lines < 28, f"{locale}/{width}: label wraps"
        assert submit.evaluate("n => getComputedStyle(n).backgroundColor") == "rgb(13, 58, 48)"

    # Wrong password: the button recovers and the message reports the error.
    submit.click()
    assert_busy(LABELS[locale][0])
    shot(page, f"{locale}-{width}-2-signing.png")
    wait_for("identity").fulfill(status=400, content_type="application/json",
                                 body=json.dumps({"error": {"message": "INVALID_LOGIN_CREDENTIALS"}}))
    page.wait_for_function("document.querySelector('#authMessage').textContent !== ''")
    assert submit.inner_text() == idle and submit.is_enabled()
    shot(page, f"{locale}-{width}-4-error.png")

    # Correct password: both stages are named, then a failed feed still recovers.
    submit.click()
    assert_busy(LABELS[locale][0])
    wait_for("identity").fulfill(status=200, content_type="application/json", body=json.dumps(
        {"idToken": "a.b.c", "refreshToken": "r", "expiresIn": "3600", "localId": "u", "email": "player@example.com"}))
    wait_for("identity").fulfill(status=200, content_type="application/json", body=json.dumps(
        {"users": [{"localId": "u", "email": "player@example.com", "emailVerified": True}]}))
    assert_busy(LABELS[locale][1])
    shot(page, f"{locale}-{width}-3-loading.png")
    wait_for("feed").fulfill(status=401, content_type="application/json", body='{"error":"unauthorized"}')
    page.wait_for_function("document.querySelector('#authSubmit').dataset.busy === '0'")
    assert submit.inner_text() == idle
    assert page.locator("#authPassword").input_value() == ""
    page.context.close()


def main():
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=browser_path())
        for locale in LABELS:
            for width in (1280, 390):
                check(browser, locale, width)
        browser.close()
    print("auth progress browser checks passed")


if __name__ == "__main__":
    main()
