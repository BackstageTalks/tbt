"""Loopback-only real browser + pinned Lighthouse, two clean synthetic web trees.

Only sanitized numerical observations and synthetic header screenshots survive.
No external API or authenticated live account. The same seed script supplies a
synthetic session; real application boot, feed rendering and loader are intact.
"""
from __future__ import annotations
import argparse, contextlib, datetime as dt, json, math, mimetypes, os
from pathlib import Path
import statistics, subprocess, tempfile, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit, unquote
from urllib.request import urlopen

LOOPBACK = "127.0.0.1"
TOKEN = "SYNTHETIC_LOCAL_ONLY"
CHROME_FLAGS = (
    "--headless=new", "--disable-dev-shm-usage", "--no-sandbox",
    "--proxy-server=http://127.0.0.1:9", "--proxy-bypass-list=127.0.0.1",
    "--disable-background-networking", "--disable-component-update", "--disable-sync",
    "--disable-pings", "--no-first-run",
)
READY= """()=>{
  const shell=document.querySelector('#appShell'),profile=document.querySelector('#profileName'),
    hub=document.querySelector('#dailyHub'),view=document.querySelector('#predictionsView'),
    pick=document.querySelector('#dailyHubBody tr:not(.hub-row-locked) .hub-pick');
  return !!(shell&&!shell.hidden&&profile?.textContent==='Synthetic QA'
    &&!document.querySelector('#authDialog')?.open&&!document.querySelector('#bootSplash')
    &&hub&&!hub.hidden&&hub.getClientRects().length&&view&&!view.hidden
    &&pick?.getClientRects().length&&pick.textContent.includes('Synthetic Player A'));
}"""
SEED = """<script>
localStorage.setItem('blinq_v4_session',JSON.stringify({provider:'firebase',
  access_token:'SYNTHETIC_LOCAL_ONLY',refresh_token:'',expires_at:4102444800}));
localStorage.setItem('blinq_v4_session_epoch','synthetic-lighthouse-fixed');
localStorage.setItem('blinq_cookie_consent_v1','essential');
document.addEventListener('DOMContentLoaded',()=>{
  let sent=false;
  const check=()=>{
    if(sent)return;
    if((__READY__)()){
      sent=true;observer.disconnect();
      fetch('/__synthetic_fixture_ready',{method:'POST',body:String(performance.now())}).catch(()=>{});
    }
  };
  const observer=new MutationObserver(check);observer.observe(document.body,{subtree:true,
    childList:true,attributes:true,attributeFilter:['hidden','open'],characterData:true});
  check();
});
</script>""".replace("__READY__",READY)
SCREEN={"mobile":True,"width":390,"height":844,"deviceScaleFactor":2}
THROTTLING={"requestLatencyMs":150,"downloadThroughputKbps":1638.4,
            "uploadThroughputKbps":750,"cpuSlowdownMultiplier":4}
# A single timestamp shared across before+after; no private data.
def build_feed(now:dt.datetime):
    future=(now+dt.timedelta(hours=3)).isoformat()
    row={"event_id":"synthetic-match-1","scheduled_at":future,"tour":"ATP",
         "tournament":"Synthetic Tournament","surface":"hard","best_of":3,
         "player1":{"id":"fixture-p1","name":"Synthetic Player A","rank":22,"probability":0.65},
         "player2":{"id":"fixture-p2","name":"Synthetic Player B","rank":41,"probability":0.35},
         "winner_id":"fixture-p1","selection_id":"fixture-p1","market":"match_winner",
         "pick":"Synthetic Player A","model_probability":0.65,"odds":1.65}
    return {"generated_at":now.isoformat(),"stale":False,
            "account":{"id":"synthetic-local-qa","name":"Synthetic QA","email":"qa@example.invalid",
                       "plan":"rookie","status":"active","is_admin":False,
                       "project_groups":[{"id":"fixture-group","name":"Synthetic Group","joined":True,"active":True}]},
            "entitlements":{"daily_pick_count":1,"member_daily_pick_count":1,
              "sections":{"daily":{"enabled":True,"display_state":"active","visible_picks":1,
                "total":1,"returned":1,"locked_count":0,"slot_states":["active"],"blur_remaining":False}}},
            "upcoming":[row],"daily_picks":[row],"top_daily_picks":[row],"prime_picks":[],
            "value_picks":[],"doubles_picks":[],"ace_picks":[],"sg_picks":[],
            "results":[],"performance":{},"history":{},
            "dashboard_kpi_cards":[],"model":{"version":"synthetic"}}
def json_bytes(data):return json.dumps(data,separators=(",",":")).encode()
class FixtureServer(ThreadingHTTPServer):
    daemon_threads=True
    def __init__(self,web,feed):
        self.web=web.resolve(strict=True);self.feed=feed;self.ready_times=[];self.feed_count=0
        super().__init__((LOOPBACK,0),Handler)
    @property
    def url(self):return f"http://{LOOPBACK}:{self.server_port}/index.html?lang=sk"
class Handler(BaseHTTPRequestHandler):
    def log_message(self,*args):pass
    def send(self,status,data=b"",mime="application/json"):
        self.send_response(status);self.send_header("Content-Type",mime)
        self.send_header("Content-Length",str(len(data)));self.send_header("Cache-Control","no-store")
        self.send_header("X-Content-Type-Options","nosniff");self.end_headers()
        if self.command!="HEAD":self.wfile.write(data)
    def do_HEAD(self):self.do_GET()
    def do_POST(self):
        path=urlsplit(self.path).path
        if path=="/__synthetic_fixture_ready":
            n=int(self.headers.get("Content-Length","0"))
            if 1<=n<=64:
                try:value=float(self.rfile.read(n))
                except (ValueError,TypeError):return self.send(400)
                if math.isfinite(value) and 0<value<120000:
                    self.server.ready_times.append(value);return self.send(204)
        # No writes to application APIs, no redirects.
        return self.send(405)
    def do_GET(self):
        path=unquote(urlsplit(self.path).path)
        if path=="/api/v1/auth/config":
            return self.send(200,json_bytes({"enabled":True,"provider":"firebase","project_id":"blinq-182",
                "auth_domain":"blinq-182.firebaseapp.com","server_ready":True,"release":"synthetic"}))
        if path=="/api/v1/ui-config":return self.send(200,json_bytes({"configured":False}))
        if path.startswith("/api/v1/"):
            if self.headers.get("X-Blinq-Access-Token")!=TOKEN:return self.send(401)
            if path=="/api/v1/feed":
                self.server.feed_count+=1;return self.send(200,json_bytes(self.server.feed))
            if path=="/api/v1/insights":return self.send(200,json_bytes({"items":[],"unread":0}))
            if path=="/api/v1/project-groups":return self.send(200,json_bytes({"items":[],"groups":[]}))
            if path=="/api/v1/results":return self.send(200,json_bytes({"results":[],"items":[],"total":0}))
            # Irrelevant background reads get deterministic empty responses.
            return self.send(200,json_bytes({"items":[]}))
        f=(self.server.web/(path.lstrip("/") or "index.html")).resolve()
        if self.server.web not in f.parents or not f.is_file():return self.send(404)
        data=f.read_bytes();mime=mimetypes.guess_type(f.name)[0] or "application/octet-stream"
        if f==self.server.web/"index.html":
            assert data.count(b"</head>")==1
            data=data.replace(b"</head>",SEED.encode()+b"\n</head>",1)
        return self.send(200,data,mime)
@contextlib.contextmanager
def serve(web,feed):
    server=FixtureServer(web,feed)
    t=threading.Thread(target=server.serve_forever,daemon=True);t.start()
    try:yield server
    finally:server.shutdown();server.server_close();t.join(timeout=3)
def safe_environment(home,chrome):
    home.mkdir(parents=True,exist_ok=True)
    return {"PATH":os.environ["PATH"],"HOME":str(home),"TMPDIR":str(home),
            "CHROME_PATH":str(chrome),"CI":"true","LANG":"C.UTF-8"}
def screenshot(server,chrome,out,label):
    from playwright.sync_api import sync_playwright
    with sync_playwright() as pw:
        browser=pw.chromium.launch(executable_path=str(chrome),args=list(CHROME_FLAGS))
        try:
            for width in (320,390,768,1348,1440):
                page=browser.new_page(viewport={"width":width,"height":844},
                    is_mobile=width<=900,has_touch=width<=900,device_scale_factor=1)
                page.route("**/*",lambda route:route.continue_() if urlsplit(route.request.url).hostname==LOOPBACK else route.abort())
                page.goto(server.url,wait_until="domcontentloaded")
                page.wait_for_function(READY,timeout=20000)
                assert page.evaluate("innerWidth")==width
                page.locator(".header-top").screenshot(path=str(out/f"{label}-{width}.png"))
                page.close()
        finally:browser.close()
def score_report(raw):
    if raw.get("runtimeError") or raw.get("lighthouseVersion")!="13.0.0":
        raise RuntimeError("Lighthouse did not complete expected version")
    settings=raw.get("configSettings",{})
    if settings.get("formFactor")!="mobile" or settings.get("throttlingMethod")!="devtools":
        raise RuntimeError("Lighthouse configuration mismatch")
    screen=settings.get("screenEmulation",{})
    if screen.get("mobile") is not True or any(
        type(screen.get(k)) not in (int,float) or screen[k]!=v
        for k,v in SCREEN.items() if k!="mobile"):
        raise RuntimeError("Lighthouse screen configuration mismatch")
    throttle=settings.get("throttling",{})
    if any(type(throttle.get(k)) not in (int,float) or not math.isclose(throttle[k],v,rel_tol=1e-9)
           for k,v in THROTTLING.items()):
        raise RuntimeError("Lighthouse throttle configuration mismatch")
    lcp=raw["audits"]["largest-contentful-paint"]["numericValue"]
    scores={k:raw["categories"][k]["score"] for k in ("performance","accessibility")}
    if type(lcp) not in (int,float) or not math.isfinite(lcp) or lcp<=0:
        raise RuntimeError("Lighthouse LCP not measured")
    if any(type(v) not in (int,float) or not math.isfinite(v) or not 0<=v<=1 for v in scores.values()):
        raise RuntimeError("Lighthouse score not measured")
    # Keep raw values for threshold checks; never round a failing number into a pass.
    return {"lcp_ms":lcp,**{k:100*v for k,v in scores.items()}}
# Only emit fixed classifications, never Lighthouse raw logs or URLs.
def diagnostic_code(data):
    lower=data.lower()
    patterns=(
      ("unknown argument","CLI_ARGUMENT"),("invalid values","CLI_ARGUMENT"),
      ("cannot find module","CLI_MODULE"),("econnrefused","CDP_REFUSED"),
      ("chrome could not be started","CHROME_START"),("devtools port","CDP_PORT"),
      ("no usable sandbox","CHROME_SANDBOX"),("error while loading shared libraries","CHROME_LIBRARIES"),
      ("protocol timeout","CDP_TIMEOUT"),("page_hung","PAGE_HUNG"),
      ("no_fcp","NO_FCP"),("no_lcp","NO_LCP"),("err_connection_refused","NAVIGATION_REFUSED"),
      ("target closed","CDP_TARGET_CLOSED"),("socket hang up","CDP_SOCKET_CLOSED"),
      ("runtime error","LIGHTHOUSE_RUNTIME_ERROR"),("net::err_","NAVIGATION_ERROR"),
    )
    return next((code for pattern,code in patterns if pattern in lower),"UNCLASSIFIED")
def safe_runtime_code(raw):
    code=raw.get("runtimeError",{}).get("code") if isinstance(raw.get("runtimeError"),dict) else None
    known={"NO_FCP","NO_LCP","PAGE_HUNG","ERRORED_DOCUMENT_REQUEST","CHROME_INTERSTITIAL_ERROR",
           "PROTOCOL_TIMEOUT","NO_DCL","TRACING_ALREADY_STARTED","NO_SCREENSHOTS","NO_NAVSTART"}
    return code if code in known else "UNCLASSIFIED"
@contextlib.contextmanager
def local_chrome(chrome,work):
    # The same Playwright-installed executable used by the successful screenshots.
    # A fresh user-data dir and a kernel-selected loopback CDP port on each run.
    profile=work/"chrome-profile";profile.mkdir()
    log=work/"chrome-stderr.txt"
    env=safe_environment(work/"home",chrome)
    with log.open("wb") as stream:
        proc=subprocess.Popen([str(chrome),*CHROME_FLAGS,"--remote-debugging-address=127.0.0.1",
            "--remote-debugging-port=0",f"--user-data-dir={profile}","about:blank"],
            cwd=work,env=env,stdout=stream,stderr=stream)
        try:
            active=profile/"DevToolsActivePort"
            deadline=time.monotonic()+15
            while time.monotonic()<deadline and proc.poll() is None:
                if active.is_file():
                    try:
                        port=int(active.read_text().splitlines()[0])
                        if not 1024<=port<=65535:raise ValueError("invalid loopback port")
                        with urlopen(f"http://127.0.0.1:{port}/json/version",timeout=1) as response:
                            if response.status==200:
                                break
                    except (OSError,ValueError,IndexError):
                        pass
                time.sleep(.1)
            else:
                code=diagnostic_code(log.read_bytes()[-131072:].decode(errors="replace"))
                raise RuntimeError("CHROME_ATTACH_"+code)
            yield port,env
        finally:
            # Only terminate this newly launched process, never an existing browser.
            if proc.poll() is None:
                proc.terminate()
                try:proc.wait(timeout=5)
                except subprocess.TimeoutExpired:proc.kill();proc.wait(timeout=5)
def lighthouse(server,chrome,cli,work,label,index):
    before_ready,before_feed=len(server.ready_times),server.feed_count
    with tempfile.TemporaryDirectory(prefix=f"lh-{label}-{index}-",dir=work) as d:
        d=Path(d);report=d/"report.json"
        with local_chrome(chrome,d) as (port,env):
            try:
                proc=subprocess.run([str(cli),server.url,"--no-enable-error-reporting",
                    "--output=json",f"--output-path={report}",
                    "--only-categories=performance,accessibility","--form-factor=mobile",
                    "--screenEmulation.mobile","--screenEmulation.width=390","--screenEmulation.height=844",
                    "--screenEmulation.deviceScaleFactor=2","--throttling-method=devtools",
                    "--throttling.requestLatencyMs=150","--throttling.downloadThroughputKbps=1638.4",
                    "--throttling.uploadThroughputKbps=750","--throttling.cpuSlowdownMultiplier=4",
                    "--max-wait-for-load=45000",f"--port={port}","--hostname=127.0.0.1"],
                    cwd=d,env=env,stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=100,check=False)
            except subprocess.TimeoutExpired:
                raise RuntimeError("LIGHTHOUSE_CLI_TIMEOUT") from None
        try:raw=json.loads(report.read_text()) if report.is_file() else {}
        except (ValueError,OSError):raise RuntimeError("LIGHTHOUSE_REPORT_INVALID") from None
        if not isinstance(raw,dict):raise RuntimeError("LIGHTHOUSE_REPORT_INVALID")
        if proc.returncode or not raw:
            code=safe_runtime_code(raw)
            if code=="UNCLASSIFIED":
                code=diagnostic_code((proc.stdout+proc.stderr)[-262144:].decode(errors="replace"))
            raise RuntimeError(f"LIGHTHOUSE_CLI_{code}_EXIT_{proc.returncode}")
        if len(server.ready_times)!=before_ready+1 or server.feed_count<=before_feed:
            raise RuntimeError("Lighthouse did not render full authenticated synthetic dashboard")
        if raw.get("finalDisplayedUrl")!=server.url:raise RuntimeError("Lighthouse navigation mismatch")
        return {**score_report(raw),"dashboard_ready_ms":server.ready_times[-1]}
def passes(row):
    return row["lcp_ms"]<1500 and row["performance"]>=90 and row["accessibility"]>=90
def main():
    parser=argparse.ArgumentParser()
    for arg in ("base-web","candidate-web","chrome","cli","out","work"):
        parser.add_argument("--"+arg,type=Path,required=True)
    a=parser.parse_args();a.out.mkdir(parents=True,exist_ok=True);a.work.mkdir(parents=True,exist_ok=True)
    chrome=a.chrome.resolve(strict=True);cli=a.cli.resolve(strict=True)
    feed=build_feed(dt.datetime.now(dt.timezone.utc))
    rows={"before":[],"after":[]}
    with serve(a.base_web,feed) as base,serve(a.candidate_web,feed) as candidate:
        servers={"before":base,"after":candidate}
        for label,server in servers.items():screenshot(server,chrome,a.out,label)
        for i in range(3):
            for label,server in servers.items():
                rows[label].append(lighthouse(server,chrome,cli,a.work,label,i))
                # Retain actual partial numerical observations even if a later
                # audit fails; never promote an incomplete run to acceptance.
                (a.out/"lighthouse-partial.json").write_text(json.dumps({
                    "status":"INCOMPLETE","acceptance_measurement":False,"samples":rows,
                    "version":"13.0.0","screen_emulation":SCREEN,"throttling":THROTTLING,
                },indent=2)+"\n")
    medians={k:{field:statistics.median(r[field] for r in samples)
        for field in ("lcp_ms","performance","accessibility","dashboard_ready_ms")} for k,samples in rows.items()}
    result={"fixture":"same synthetic authenticated full startup with real loader",
            "version":"13.0.0","form_factor":"mobile","screen_emulation":SCREEN,
            "throttling_method":"devtools","throttling":THROTTLING,"sample_count":3,
            "lcp_scope":"browser largest paint (may include loader); dashboard_ready_ms separately observed",
            "samples":rows,"medians":medians,"baseline_pass":passes(medians["before"]),
            "candidate_pass":passes(medians["after"])}
    (a.out/"lighthouse-numeric.json").write_text(json.dumps(result,indent=2)+"\n")
    (a.out/"lighthouse-partial.json").unlink(missing_ok=True)
    print("Synthetic Lighthouse report emitted; candidate "+("PASS" if result["candidate_pass"] else "FAIL"))
    return 0 if result["candidate_pass"] else 1
if __name__=="__main__":raise SystemExit(main())
