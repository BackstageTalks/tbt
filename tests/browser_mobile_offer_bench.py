"""Offline Cold Chromium benchmark. Pass baseline and candidate web directories.
Uses synthetic data, not a production feed. No external network required.
"""
import datetime
import gzip
import json
import mimetypes
import os
import statistics
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import sync_playwright


def build_feed():
    start = datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(hours=3)
    cards = [
        dict(id=str(i), tour="ATP", tournament="Bratislava", round="Qualification",
             surface="clay", scheduled_at=start.isoformat(), odds=1.75, probability=.65,
             player1=dict(id=f"a{i}", name=f"Adam Test {i}"),
             player2=dict(id=f"b{i}", name=f"Ivan Test {i}"), pick=f"Adam Test {i}")
        for i in range(12)
    ]
    return dict(account=dict(name="Test", plan="elite", status="lifetime"),
                entitlements=dict(sections={
                    k:dict(total=12, returned=12, visible_picks="ALL", enabled=True,
                           slot_states=["visible"]*12) for k in ("daily", "prime")}),
                upcoming=cards, daily_picks=cards, prime_picks=cards,
                results=[], results_boot_partial=True)


def server(root, feed):
    cache = {}
    api = {"/api/v1/auth/config": {"enabled": True, "provider": "firebase"},
           "/api/v1/feed": feed}

    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, *args):
            pass

        def do_GET(self):
            path = urlsplit(self.path).path
            if path not in cache:
                if path.startswith("/api/"):
                    body = json.dumps(api.get(path, {})).encode()
                    mime = "application/json"
                else:
                    file = (root / (path.lstrip("/") or "index.html")).resolve()
                    if not file.is_relative_to(root) or not file.is_file():
                        self.send_error(404)
                        return
                    body = file.read_bytes()
                    mime = mimetypes.guess_type(file)[0] or "application/octet-stream"
                cache[path] = gzip.compress(body, 6), mime
            blob, mime = cache[path]
            self.send_response(200)
            self.send_header("Content-Type", mime + "; charset=utf-8")
            self.send_header("Content-Encoding", "gzip")
            self.send_header("Content-Length", str(len(blob)))
            self.send_header("Content-Security-Policy", "default-src 'self' data: blob: 'unsafe-inline'")
            self.end_headers()
            self.wfile.write(blob)

    http = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=http.serve_forever, daemon=True).start()
    return http


INIT = """
localStorage.blinq_cookie_consent_v1='essential';
localStorage.blinq_v4_session=JSON.stringify({
  provider:'firebase',access_token:'fixture',expires_at:Date.now()/1000+3600
});
window.metrics={lcp:0,cls:0,inp:0,js:0,css:0,img:0,feed:0};
let start=-Infinity,last=-Infinity,score=0;
for(const type of ['largest-contentful-paint','layout-shift','event']){
  new PerformanceObserver(list=>{
    for(const entry of list.getEntries()){
      if(type==='largest-contentful-paint')metrics.lcp=entry.startTime;
      if(type==='event'&&entry.interactionId)metrics.inp=Math.max(metrics.inp,entry.duration);
      if(type==='layout-shift'&&!entry.hadRecentInput){
        if(entry.startTime-last>=1000||entry.startTime-start>=5000){
          start=entry.startTime;
          score=0;
        }
        last=entry.startTime;
        score+=entry.value;
        metrics.cls=Math.max(metrics.cls,score);
      }
    }
  }).observe({type,buffered:true,durationThreshold:16});
}
"""
READ = r"""()=>{
  for(const entry of performance.getEntriesByType('resource')){
    if(entry.responseStatus!==200)continue;
    const p=new URL(entry.name).pathname;
    const k=p.endsWith('.css')?'css':p.endsWith('.js')?'js':
      p.endsWith('/feed')?'feed':/\.(svg|webp|jpe?g|png|gif|avif)$/i.test(p)?'img':null;
    if(k)metrics[k]+=entry.encodedBodySize;
  }
  return metrics;
}"""


def measure(browser, port, width, screenshot):
    context = browser.new_context(viewport=dict(width=width, height=844),
                                  is_mobile=width < 800, has_touch=width < 800,
                                  service_workers="block")
    try:
        page = context.new_page()
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        dev = context.new_cdp_session(page)
        dev.send("Network.enable")
        dev.send("Network.emulateNetworkConditions", dict(
            offline=False, latency=60, downloadThroughput=9000000 / 8,
            uploadThroughput=1500000 / 8, connectionType="cellular4g"))
        dev.send("Emulation.setCPUThrottlingRate", dict(rate=4))
        page.add_init_script(INIT)
        page.goto(f"http://127.0.0.1:{port}/?lang=sk")
        page.locator("#dailyHub").wait_for(state="visible")
        page.locator("#bootSplash").wait_for(state="hidden")
        page.wait_for_timeout(800)
        rows = page.locator("#dailyHubBody tr:not(.hub-row-locked)")
        assert rows.count() == 10 and rows.first.is_visible(), page.locator("body").inner_text()[:550]
        assert "Adam Test" in rows.first.inner_text()
        assert page.locator("#dashboardKpis").is_visible()
        if screenshot:
            page.screenshot(path=screenshot)
        page.locator("#profileButton").click()
        page.wait_for_timeout(500)
        result = page.evaluate(READ)
        assert not errors, errors
        assert result["lcp"] and result["feed"] and result["inp"], result
        return result
    finally:
        context.close()


if __name__ == "__main__":
    before, after = sys.argv[1:]
    fixture = build_feed()
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.getenv("CHROMIUM_PATH"))
        for label, directory in [("before", before), ("after", after)]:
            with server(Path(directory).resolve(), fixture) as http:
                try:
                    samples = [measure(browser, http.server_port, 390, None) for _ in range(5)]
                    print(label, samples)
                    print(label, {k: statistics.median(row[k] for row in samples)
                                  for k in samples[0]})
                    for width in (360, 390, 1280):
                        measure(browser, http.server_port, width, f"{label}-{width}.png")
                finally:
                    http.shutdown()
