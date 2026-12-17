"""Loopback HTTP exercise of the Azure handler with local identity/storage adapters."""
import json
from pathlib import Path
import subprocess
import os
from shutil import copyfile
from datetime import datetime
from http.server import BaseHTTPRequestHandler, HTTPServer
from statistics import median
from threading import Thread
from time import perf_counter
from urllib.parse import parse_qsl, urlsplit
from urllib.request import Request, urlopen
from urllib.error import HTTPError

import azure.functions as func
import function_app as api
from tbt.services import entitlements
from tbt.services.dashboard_kpis import selected_dashboard_cards
from tbt.services.result_exclusions import result_bet_id
from test_dashboard_kpi_request_memo_20261115 import _row, NOW
from test_server_entitlements import feed


def test_loopback_home_projection(monkeypatch, tmp_path):
    # Apply the candidate only to disposable copies, keeping production inert.
    root = Path(__file__).resolve().parents[1]
    for name in ("api/function_app.py", "web/app.js"):
        target = tmp_path / name
        target.parent.mkdir(exist_ok=True)
        copyfile(root / name, target)
    subprocess.run(["git", "apply", str(root / "tests/fixtures/shared_home_candidate.patch")],
                   cwd=tmp_path, check=True)
    source_text = (tmp_path / "api/function_app.py").read_text()
    start = source_text.index('@app.route(route="v1/feed"')
    end = source_text.index('@app.route(route="v1/brackets"', start)
    from tbt.services.entitlements import _daily_rows
    monkeypatch.setattr(api, "_daily_rows", _daily_rows, raising=False)
    # Only the internal builder and its projection need replacement.
    import ast
    for node in ast.parse(source_text[start:end]).body:
        if isinstance(node, ast.FunctionDef) and node.name in {"feed", "_home_card_projection", "_build_authorized_feed_payload"}:
            node.decorator_list = []
            namespace = {}
            exec(compile(ast.Module(body=[node], type_ignores=[]), "<isolated candidate>", "exec"),
                 vars(api), namespace)
            monkeypatch.setattr(api, node.name, namespace[node.name], raising=False)
    monkeypatch.setattr(api, "_SHARED_HOME_KPI_CANDIDATE", False, raising=False)
    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return NOW.astimezone(tz)

    monkeypatch.setattr(entitlements, "datetime", Clock)
    source = feed()
    for i, row in enumerate(source["top_daily_picks"]):
        row.update(surface="hard" if i else "unknown", odds=1.6+i/10)
    reads = [0, 0]
    archive = []
    excluded = set()
    identities = {"test-member": "pro", "test-admin": "admin"}
    config = {"elements": {"SIDEBAR_RESULTS": {"access": {"pro": "active"}}}, "dashboard": {"results_history_window": {"pro": "7d"}, "kpi_cards": [
        {"metric": "today_picks", "period": "today"}, {"metric": "avg_odds", "period": "today"},
        {"metric": "results_success", "period": "all"}, {"metric": "auto_roi", "period": "auto"}]}}
    outage = False

    def issued(**kwargs):
        reads[0] += 1
        return source.copy()

    def support():
        reads[1] += 1
        return {"archive": (archive, None), "statuses": ({}, None),
                "exclusions": (excluded, api.AdminStorageUnavailable() if outage else None),
                "ui": ((config, None, None), None)}

    def verify(auth, settings):
        plan = identities.get((auth or "").removeprefix("Bearer "))
        if plan:
            return {"id": "fixture-"+plan, "email_verified": True, "plan": plan,
                    "status": "suspended" if plan == "suspended" else "active", "is_admin": plan == "admin"}

    for key, value in {
        "verify_user": verify, "_profile_for": lambda *a: {},
        "public_account": lambda user, **kw: dict(user),
        "_access_context_with_daily_allocation": lambda user, account, *a: dict(account),
        "is_admin": lambda user, settings: user["is_admin"],
        "_member_result_rules_cached": lambda cfg: {}, "list_project_groups": lambda **kw: {},
        "_read_feed_with_confirmed_aces_ou": issued, "_visible_issued_feed": lambda data: data,
        "_feed_support_reads_parallel": support, "attach_offer_clv": lambda data: data,
        "selected_dashboard_cards": lambda data, cfg: selected_dashboard_cards(data, cfg, now=NOW),
    }.items():
        monkeypatch.setattr(api, key, value)

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            req = func.HttpRequest("GET", self.path, headers=dict(self.headers),
                                   params=dict(parse_qsl(urlsplit(self.path).query)), body=b"")
            response = api.results_page(req) if self.path == "/api/v1/results" else api.feed(req)
            self.send_response(response.status_code)
            self.send_header("Cache-Control", response.headers["Cache-Control"])
            self.end_headers()
            self.wfile.write(response.get_body())

        def log_message(self, *args):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    thread = Thread(target=server.serve_forever)
    thread.start()

    def get(token="test-member", route="feed"):
        req = Request(f"http://127.0.0.1:{server.server_port}/api/v1/{route}",
                      headers={"X-Blinq-Access-Token": token})
        try:
            response = urlopen(req, timeout=5)
        except HTTPError as error:
            response = error
        with response:
            assert "no-store" in response.headers["Cache-Control"]
            if route.startswith("feed") and api._SHARED_HOME_KPI_CANDIDATE and response.status == 200:
                assert response.headers["Cache-Control"] == "private, no-store"
            return response.status, json.load(response)

    try:
        for size in (8, 1000):
            archive[:] = [_row(str(i), 1, "top_daily", bool(i%3), selection="a") for i in range(size)]
            monkeypatch.setattr(api, "_SHARED_HOME_KPI_CANDIDATE", False)
            baseline = get("test-admin")[1]
            admin_daily = baseline["daily_picks"]
            prices = [r["odds"] for r in admin_daily if r["surface"] != "unknown"]
            times = [[], []]
            for i in range(20):
                pair = {}
                for arm in ((0, 1) if i%2 else (1, 0)):
                    monkeypatch.setattr(api, "_SHARED_HOME_KPI_CANDIDATE", bool(arm))
                    before = reads[:]
                    start = perf_counter()
                    status, pair[arm] = get(route="feed?blinq_feed_view=bootstrap")
                    times[arm].append((perf_counter()-start)*1000)
                    assert status == 200 and reads == [n+1 for n in before]
                cards = pair[1].pop("dashboard_kpi_cards")
                pair[0].pop("dashboard_kpi_cards")
                assert pair[0] == pair[1] and pair[1]["daily_picks"] and pair[1]["results_boot_partial"] and not pair[1]["results"]
                assert cards[0]["value"] == baseline["entitlements"]["daily_pick_count"]
                assert cards[1]["value"] == sum(prices)/len(prices)
                for card, old in zip(cards[2:], baseline["dashboard_kpi_cards"][2:]):
                    assert card["value"] == old["value"] and card["value"] is not None
                assert all(set(c) <= {"metric","period","value","selected_period","shared_today"} for c in cards)
            print(size, [(round(median(t),2),round(sorted(t)[18],2)) for t in times])
        monkeypatch.setattr(api, "_SHARED_HOME_KPI_CANDIDATE", False)
        original_page = get(route="results")
        monkeypatch.setattr(api, "_SHARED_HOME_KPI_CANDIDATE", True)
        assert original_page == get(route="results")
        assert original_page[0] == 200 and original_page[1]["results"]
        identities["test-member"] = "rookie"
        reduced = get()[1]
        assert len(reduced["daily_picks"]) < len(pair[1]["daily_picks"])
        identities["test-member"] = "pro"
        if os.environ.get("BLINQ_TEST_HOME_CHROMIUM"):
            from playwright.sync_api import sync_playwright
            from browser_admin_dashboard_setting import ORIGIN, static_route
            from urllib.parse import urlparse

            def route_fixture(route):
                if urlparse(route.request.url).path == "/app.js":
                    script = (tmp_path / "web/app.js").read_text()
                    script = script.replace("  boot();", "  window.h={state,renderDashboardKpis};\n  boot();")
                    route.fulfill(content_type="application/javascript", body=script)
                else:
                    static_route(route)

            with sync_playwright() as playwright:
                browser = playwright.chromium.launch(executable_path="/usr/bin/chromium")
                for width in (390, 1440):
                    page = browser.new_page(viewport={"width": width, "height": 950})
                    page.route("**/*", route_fixture)
                    page.goto(ORIGIN+"/index.html?lang=sk", wait_until="networkidle")
                    page.wait_for_function("window.h && h.state.ui")
                    rendered = {}
                    for label, token, enabled in (("admin","test-admin",False),
                                                  ("before","test-member",False),
                                                  ("after","test-member",True)):
                        monkeypatch.setattr(api, "_SHARED_HOME_KPI_CANDIDATE", enabled)
                        response = page.request.get(f"http://127.0.0.1:{server.server_port}/api/v1/feed?blinq_feed_view=bootstrap",
                                                    headers={"X-Blinq-Access-Token": token})
                        assert response.ok
                        rendered[label] = page.evaluate("""([feed,cfg])=>{
                          h.state.feed=feed; Object.assign(h.state.ui.dashboard,cfg.dashboard);
                          document.getElementById('appShell').hidden=false;
                          document.getElementById('bootSplash')?.remove();
                          h.renderDashboardKpis();
                          return [...document.querySelectorAll('#dashboardKpis article')].map(e=>e.textContent);
                        }""", [response.json(), config])
                        if label != "admin":
                            directory = Path(os.environ["BLINQ_TEST_HOME_CHROMIUM"])
                            directory.mkdir(parents=True, exist_ok=True)
                            page.locator("#dashboardKpis").screenshot(path=directory/f"{label}-{width}.png")
                    assert len(rendered["admin"])==4 and rendered["after"]==rendered["admin"]
                    assert rendered["before"]!=rendered["after"]
                    page.close()
                browser.close()
        monkeypatch.setattr(api, "_SHARED_HOME_KPI_CANDIDATE", True)
        archive[:] = [_row("0", 1, "top_daily", True)]
        assert get()[1]["dashboard_kpi_cards"][2]["value"] == 1
        pub = archive[0]["market_publications"][0]
        pub["result"].update(correct=False, profit_units=-1)
        assert get()[1]["dashboard_kpi_cards"][2]["value"] == 0
        excluded.add(result_bet_id(archive[0], pub))
        assert get()[1]["dashboard_kpi_cards"][2]["value"] is None
        excluded.clear()
        outage = True
        assert get()[1]["dashboard_kpi_cards"][2]["value"] is None
        identities["test-member"] = "suspended"
        assert get()[0] == 403
        identities.clear()
        assert get()[0] == get("")[0] == 401
    finally:
        server.shutdown()
        thread.join()
        server.server_close()
