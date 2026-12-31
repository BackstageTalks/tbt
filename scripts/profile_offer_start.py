"""Offline diagnostic only. Test a non-blocking admin sheet in memory at equal content."""
import argparse
import hashlib
import json
from pathlib import Path
import re
from statistics import median
from urllib.parse import urlsplit, unquote

from playwright.sync_api import sync_playwright

WEB = Path(__file__).resolve().parents[1] / "web"
ORIGIN = "https://offline.invalid"


def profile(browser, width, experiment):
    context = browser.new_context(viewport={"width": width, "height": 844}, service_workers="block")
    page = context.new_page()
    client = context.new_cdp_session(page)
    client.send("Emulation.setCPUThrottlingRate", {"rate": 4})
    client.send("DOM.enable")
    client.send("CSS.enable")
    sheets = {}
    def stylesheet(event):
        h = event["header"]
        sheets[h["styleSheetId"]] = urlsplit(h["sourceURL"]).path
    client.on("CSS.styleSheetAdded", stylesheet)
    client.send("CSS.startRuleUsageTracking")
    def serve(route):
        url = urlsplit(route.request.url)
        path = (WEB / (unquote(url.path).lstrip("/") or "index.html")).resolve()
        if (url.netloc != "offline.invalid" or url.scheme != "https" or not path.is_relative_to(WEB)
                or not path.is_file() or path.suffix not in {".js", ".css", ".html", ".woff2", ".svg", ".png", ".webp"}):
            return route.abort()
        if experiment and path == WEB / "index.html":
            html = path.read_text(encoding="utf-8")
            html, count = re.subn(r'<link rel="stylesheet" href="/telegram-admin.css',
                                  """<link media="print" onload="this.media='all'" rel="stylesheet" href="/telegram-admin.css""", html)
            assert count == 1
            return route.fulfill(body=html, content_type="text/html")
        route.fulfill(path=path)
    context.route("**/*", serve)
    try:
        page.goto(ORIGIN, wait_until="load", timeout=25000)
        page.wait_for_function("document.body.innerText.trim() && performance.getEntriesByName('first-contentful-paint').length", timeout=10000)
        page.wait_for_timeout(1000)
        stats = page.evaluate("""() => ({
          fcp: performance.getEntriesByName('first-contentful-paint')[0]?.startTime ?? null,
          dcl: performance.getEntriesByType('navigation')[0].domContentLoadedEventEnd,
          adminLoaded: [...document.styleSheets].some(s=>s.href?.includes('telegram-admin.css') &&
            matchMedia(s.media.mediaText || 'all').matches),
          content: document.body.innerText
        })""")
        content = stats.pop("content")
        if not content.strip() or not stats["fcp"] or not stats["adminLoaded"]:
            raise ValueError(("incomplete page", len(content), stats))
        stats["content"] = hashlib.sha256(content.encode()).hexdigest()
        stats["pixels"] = hashlib.sha256(page.screenshot(animations="disabled")).hexdigest()
        rules = client.send("CSS.stopRuleUsageTracking")["ruleUsage"]
        for file in ("telegram-admin.css", "blinq-app.css"):
            usage = [r for r in rules if sheets.get(r["styleSheetId"]) == "/" + file]
            stats[file] = [sum(r["used"] for r in usage), len(usage)]
        return stats
    finally:
        context.close()


def run(n, channel):
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel=channel, args=["--disable-background-networking", "--host-resolver-rules=MAP * ~NOTFOUND"])
        for width in (390,1440):
            pairs = [{variant: profile(browser, width, variant) for variant in (i%2,1-i%2)} for i in range(n)]
            print(json.dumps({"width":width, "pairs":n, "same_content": all(a[0]["content"]==a[1]["content"] for a in pairs),
                "same_pixels":all(a[0]["pixels"]==a[1]["pixels"] for a in pairs),
                "baseline":pairs[0][0], "median_ms": {k:[median(a[v][k] for a in pairs) for v in (0,1)] for k in ("fcp","dcl")}}), flush=True)
        browser.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--channel", default="chromium")
    parser.add_argument("--pairs", type=int, default=5)
    args = parser.parse_args()
    run(args.pairs, args.channel)
