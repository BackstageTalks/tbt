"""Real Chromium: Results hydration must not block first dashboard or alter loader.

Only deterministic local fixtures, no production credentials or CDB writes.
"""
import json
import os
import time
from urllib.parse import parse_qs, urlparse
from zoneinfo import ZoneInfo

from playwright.sync_api import sync_playwright
from browser_runtime_r43 import ORIGIN, WEB, browser_path, static_route


def result_row(event_id, days_ago):
    from datetime import datetime, timedelta, timezone, time as dt_time
    zone = ZoneInfo('Europe/Bratislava')
    betting_day = (datetime.now(zone) - timedelta(hours=6)).date()
    scheduled = datetime.combine(betting_day - timedelta(days=days_ago), dt_time(hour=12), tzinfo=zone).astimezone(timezone.utc)
    issued = scheduled - timedelta(hours=5)
    return {
        "event_id": event_id,
        "scheduled_at": scheduled.isoformat(),
        "tour": "ATP",
        "surface": "hard",
        "player1": {"id": event_id + "-p1", "name": "One"},
        "player2": {"id": event_id + "-p2", "name": "Two"},
        "market_publications": [{
            "section": "top_daily", "market": "match_winner",
            "selection_id": event_id + "-p1", "selection": "One",
            "issued_at": issued.isoformat(), "odds": 1.8,
            "result": {"correct": True, "staked_units": 1, "profit_units": 0.8},
        }],
    }


def main():
    full = [result_row("today", 0), result_row("recent", 1), result_row("history", 40)]
    for width in (390, 1440):
        requests = []
        def intercept(route):
            path = urlparse(route.request.url).path
            if path == "/app.js":
                source = (WEB / "app.js").read_text(encoding="utf-8")
                assert source.count("  boot();") == 1
                source = source.replace("  boot();", """
  const originalResultsFilter=filteredResults;
  window.lazyResultsFilterCalls=0;
  filteredResults=(...args)=>{
    const scoped=Array.isArray(resultsRenderFilteredRows)
      &&(args[0]||state.resultsFilters)===state.resultsFilters;
    if(!scoped)window.lazyResultsFilterCalls++;
    return originalResultsFilter(...args);
  };
  const oldRenderNavigation=renderNavigation,oldRenderMarkets=renderMarketSections,
    oldRenderPreview=renderDashboardResultsPreview;
  window.blinqRouteRenderCounts={navigation:0,markets:0,preview:0};
  renderNavigation=(...args)=>{window.blinqRouteRenderCounts.navigation++;return oldRenderNavigation(...args);};
  renderMarketSections=(...args)=>{window.blinqRouteRenderCounts.markets++;return oldRenderMarkets(...args);};
  renderDashboardResultsPreview=(...args)=>{window.blinqRouteRenderCounts.preview++;return oldRenderPreview(...args);};
  window.lazyResultsTest={state,setRoute,loadRecentResults,loadCompleteResults,renderDashboardKpis,
    renderCounts:()=>({...window.blinqRouteRenderCounts}),
    resetRenderCounts:()=>{window.blinqRouteRenderCounts={navigation:0,markets:0,preview:0};},
    scheduleResultsPreload:()=>scheduleResultsPreload(feedGeneration),
    reuseHydratedResultsOnRefresh,loadFeed,
    resultsMemoState:()=>resultsRouteMemo?{hits:resultsRouteMemo.hits,
      key:resultsRouteMemo.key,account:resultsRouteMemo.feed?.account?.id||''}:null,
    resultKey:()=>resultsRouteKey(),
    setResultDay:()=>{lastFeedBettingDay=bratislavaBettingDayKey(Date.now(),6);},
    };
  boot();""")
                route.fulfill(content_type="application/javascript", body=source)
                return
            if path == "/api/v1/results":
                params = parse_qs(urlparse(route.request.url).query)
                scope = params.get("window_days", [""])[0]
                assert scope in ("1", "3", "30", ""), scope
                requests.append((route.request, time.monotonic(), scope))
                limit = 500 if scope == "1" else 2000
                assert params.get("limit") == [str(limit)], params
                assert params.get("page") == ["0"], params
                assert route.request.headers.get("x-blinq-access-token") == "fixture-token"
                rows = full[:1] if scope == "1" else full[:2] if scope in ("3", "30") else full
                route.fulfill(status=200, content_type="application/json", body=json.dumps({
                    "results": rows, "page": 0, "limit": limit,
                    "total": len(rows), "has_more": False, "snapshot": "fixture-snapshot",
                    **({"scope_days": int(scope)} if scope else {}),
                }))
                return
            static_route(route)

        with sync_playwright() as pw:
            browser = pw.chromium.launch(
                headless=True,
                executable_path=os.getenv("BLINQ_BROWSER") or browser_path()
            )
            try:
                context = browser.new_context(viewport={"width": width, "height": 900})
                context.route("**/*", intercept)
                page = context.new_page()
                errors = []
                page.on("pageerror", lambda e: errors.append(str(e)))
                page.goto(ORIGIN + "/index.html?lang=sk", wait_until="networkidle")
                page.wait_for_function("window.lazyResultsTest && window.lazyResultsTest.state.ui")
                # The shared BlinQ logo uses an embedded compact WebP raster.
                # Verify it decodes to visible pixels at mobile and desktop
                # viewport sizes, not merely that its image request returned 200.
                logo = page.evaluate("""async () => {
                  const img = new Image();
                  img.src = '/assets/blinq_logo.svg';
                  await img.decode();
                  const canvas = document.createElement('canvas');
                  canvas.width = 450; canvas.height = 225;
                  const ctx = canvas.getContext('2d');
                  ctx.drawImage(img, 0, 0, 450, 225);
                  const rgba = ctx.getImageData(0, 0, 450, 225).data;
                  let visible = 0;
                  for (let n = 3; n < rgba.length; n += 4) {
                    if (rgba[n] > 10) visible++;
                  }
                  return {naturalWidth: img.naturalWidth,
                    naturalHeight: img.naturalHeight, visible};
                }""")
                assert logo["naturalWidth"] > 0 and logo["naturalHeight"] > 0, (width, logo)
                assert logo["visible"] > 1000, (width, logo)
                assert page.locator("#bootSplash img[src*='blinq-loader.gif']").count() in (0, 1)
                scheduled_at = time.monotonic()
                before = page.evaluate("""(row) => {
                  const t=window.lazyResultsTest;
                  localStorage.setItem('blinq_v4_session_epoch','fixture-epoch');
                  localStorage.setItem('blinq_v4_session',JSON.stringify({
                    provider:'firebase',access_token:'fixture-token',
                    refresh_token:'fixture-refresh',expires_at:Date.now()/1000+3600
                  }));
                  t.state.feed={
                    account:{id:'fixture-user',email:'user@example.test',plan:'admin',role:'admin',is_admin:true,status:'active'},
                    entitlements:{results:true,result_categories:['top_daily']},
                    upcoming:[],results:[row],results_boot_partial:true,
                    results_snapshot:'fixture-snapshot',
                    dashboard_kpi_cards:[],performance:{},model:{}
                  };
                  document.getElementById('appShell').hidden=false;
                  const dialog=document.getElementById('authDialog');
                  if(dialog.open)dialog.close();
                  t.setRoute('predictions',false);
                  const kpis=document.getElementById('dashboardKpis').textContent;
                  // Both viewports start on Predictions; only Today can preload.
                  Object.defineProperty(document,'readyState',{configurable:true,get:()=> 'loading'});
                  t.scheduleResultsPreload();
                  delete document.readyState;
                  return {kpis,partial:t.state.feed.results_boot_partial};
                }""", full[0])
                assert before["partial"] is True, before
                assert before["kpis"].strip(), (width, before)
                page.wait_for_timeout(350)
                assert len(requests) == 0, "Background Today started before page load"
                page.evaluate("window.dispatchEvent(new Event('load'))")
                page.wait_for_function(
                    "window.lazyResultsTest.state.feed.results_today_ready === true",
                    timeout=15000,
                )
                assert len(requests) == 1 and requests[0][2] == "1", (width, requests)
                assert page.evaluate("window.lazyResultsTest.state.feed.results_boot_partial") is True
                assert requests[0][1] - scheduled_at >= 4.8
                # Wait past the old 30-day and full-history background stages.
                page.wait_for_timeout(4200)
                assert [entry[2] for entry in requests] == ["1"], (width, requests)
                page.evaluate("window.lazyResultsTest.setRoute('results',false)")
                assert len(requests) == 1, "Opening preloaded Today fetched again"
                hydrated = page.evaluate("""() => ({
                  rows: window.lazyResultsTest.state.feed.results.map(x=>x.event_id),
                  rendered: document.getElementById('routePanel').textContent,
                  overflow: document.documentElement.scrollWidth-window.innerWidth
                })""")
                assert hydrated["rows"] == ["today"], (width, hydrated)
                # A fresh authorized bootstrap with the same ledger reuses
                # hydrated rows; revocation or changed revision fails closed.
                reuse = page.evaluate("""() => {
                  const t=window.lazyResultsTest, old=t.state.feed;
                  const next={
                    account:{...old.account},entitlements:{...old.entitlements},
                    results:[],results_boot_partial:true,results_snapshot:'fixture-snapshot'
                  };
                  const retained=t.reuseHydratedResultsOnRefresh(next);
                  const reused=next.results===old.results&&next.results_boot_partial===true
                    &&next.results_today_ready===true&&next.results_recent_ready===false;
                  const denied={
                    account:{...old.account},entitlements:{results:false},
                    results:[],results_boot_partial:true,results_snapshot:'fixture-snapshot'
                  };
                  const refused=t.reuseHydratedResultsOnRefresh(denied);
                  return {retained,reused,refused,deniedEmpty:denied.results.length===0};
                }""")
                assert reuse == {"retained": True, "reused": True,
                                 "refused": False, "deniedEmpty": True}, (width, reuse)
                # Three days must read three days only; a longer period follows on demand.
                waiting = page.evaluate("""() => {
                  const t=window.lazyResultsTest;
                  t.state.resultsFilters.window='3';
                  t.setRoute('results',false);
                  return {filters:Boolean(document.getElementById('resultsWindow')),
                    text:document.querySelector('#routePanel .state-card')?.textContent||''};
                }""")
                assert waiting["filters"] and "3" in waiting["text"], (width, waiting)
                page.wait_for_function(
                    "window.lazyResultsTest.state.feed.results_recent_days === 3", timeout=15000,
                )
                assert [entry[2] for entry in requests] == ["1", "3"]
                page.evaluate("""() => {
                  const t=window.lazyResultsTest;
                  t.state.resultsFilters.window='30';
                  t.setRoute('results',false);
                }""")
                page.wait_for_function(
                    "window.lazyResultsTest.state.feed.results_recent_days === 30", timeout=15000,
                )
                assert [entry[2] for entry in requests] == ["1", "3", "30"]
                assert page.evaluate(
                    "window.lazyResultsTest.state.feed.results.map(r=>r.event_id)"
                ) == ["today", "recent"], width
                # Full history fails after the member already picked 3 days:
                # the chosen period must load instead of waiting forever.
                page.evaluate("""() => {
                  const t=window.lazyResultsTest,auth=window.BlinqAuth,original=auth.resultsPage;
                  let fail;
                  auth.resultsPage=()=>new Promise((_,reject)=>{fail=reject;});
                  t.state.resultsFilters.window='all';
                  t.setRoute('results',false);
                  auth.resultsPage=original;
                  t.state.feed.results_recent_ready=false;
                  t.state.feed.results_recent_days=0;
                  t.state.resultsFilters.window='3';
                  t.setRoute('results',false);
                  fail(new Error('fixture failure'));
                }""")
                page.wait_for_function(
                    "window.lazyResultsTest.state.feed.results_recent_days === 3", timeout=5000,
                )
                assert [entry[2] for entry in requests] == ["1", "3", "30", "3"]
                # The same for Today when a longer period fails in the meantime.
                page.evaluate("""() => {
                  const t=window.lazyResultsTest,auth=window.BlinqAuth,original=auth.resultsPage;
                  let fail;
                  auth.resultsPage=()=>new Promise((_,reject)=>{fail=reject;});
                  Object.assign(t.state.feed,{results_today_ready:false,
                    results_recent_ready:false,results_recent_days:0});
                  t.state.resultsFilters.window='3';
                  t.setRoute('results',false);
                  auth.resultsPage=original;
                  t.state.resultsFilters.window='today';
                  t.setRoute('results',false);
                  fail(new Error('fixture failure'));
                }""")
                page.wait_for_function(
                    "window.lazyResultsTest.state.feed.results_today_ready === true", timeout=5000,
                )
                assert [entry[2] for entry in requests] == ["1", "3", "30", "3", "1"]
                requests.pop()
                requests.pop()
                page.evaluate("""() => {
                  const t=window.lazyResultsTest;
                  document.querySelector('#resultsWindow').value='all';
                  document.querySelector('#resultsWindow').dispatchEvent(new Event('change',{bubbles:true}));
                  t.state.resultsFilters.window='all';
                  t.setRoute('results',false);
                }""")
                page.wait_for_function(
                    "window.lazyResultsTest.state.feed.results_boot_partial === false", timeout=15000,
                )
                assert [entry[2] for entry in requests] == ["1", "3", "30", ""]
                assert page.evaluate(
                    "window.lazyResultsTest.state.feed.results.map(r=>r.event_id)"
                ) == ["today", "recent", "history"], width
                # The user returns to Results after a feed refresh. A changed
                # authorized ledger must update in the background instead of
                # replacing the already-loaded table with a loading spinner.
                stale_view = page.evaluate("""async () => {
                  const t=window.lazyResultsTest, auth=window.BlinqAuth;
                  t.state.resultsFilters.window='all';
                  t.setRoute('predictions',false);
                  t.setResultDay();
                  const old=t.state.feed, savedRows=old.results;
                  const unrelated={...old,upcoming:[{event_id:'fresh-prediction'}],
                    results:[],results_boot_partial:true,
                    results_snapshot:'fixture-snapshot',
                    results_today_ready:false,results_recent_ready:false};
                  const originalFeed=auth.feed, originalResultsPage=auth.resultsPage;
                  t.resetRenderCounts();
                  auth.feed=async()=>unrelated;
                  try{await t.loadFeed(false,{skipUnchanged:true});}
                  finally{auth.feed=originalFeed;}
                  const bootWork=t.renderCounts();
                  t.setRoute('results',false);
                  const sameRevisionNoReload=!t.state.feed.results_boot_partial
                    &&t.state.feed.results===savedRows
                    &&!document.getElementById('routePanel').textContent.includes('Načítavam');
                  const changed={...t.state.feed,upcoming:[{event_id:'fresh-prediction-v2'}],
                    results:[],results_boot_partial:true,
                    results_snapshot:'fixture-snapshot-v2',
                    results_today_ready:false,results_recent_ready:false};
                  window.staleRefreshCalls=0;
                  window.resolveStaleRefresh=null;
                  const newRow={...savedRows[0],event_id:'newly-settled'};
                  auth.resultsPage=()=>{window.staleRefreshCalls++;return new Promise(resolve=>{
                    window.resolveStaleRefresh=()=>resolve({
                      results:[...savedRows,newRow],page:0,limit:2000,
                      total:savedRows.length+1,has_more:false,snapshot:'fixture-snapshot-v2'
                    });
                  });};
                  t.setRoute('predictions',false);
                  auth.feed=async()=>changed;
                  try{await t.loadFeed(false,{skipUnchanged:true});}
                  finally{auth.feed=originalFeed;}
                  const coldRefreshCalls=window.staleRefreshCalls;
                  t.setRoute('results',false);
                  const text=document.getElementById('routePanel').textContent;
                  const safeOldRows=t.state.feed.results===savedRows
                    &&t.state.feed.results_stale_full_ready===true
                    &&t.state.feed.results_boot_partial===true;
                  const noLoading=text.includes('One')&&!text.includes('Načítavam úplnú históriu');
                  // Capture a revocation/categorical downgrade without mutating
                  // the actual authorized workspace or its pending request.
                  const denied={...changed,results:[],entitlements:{results:false}};
                  const revoked=t.reuseHydratedResultsOnRefresh(denied);
                  const changedScope={...changed,results:[],
                    entitlements:{...old.entitlements,result_categories:['value']}};
                  const scopeReused=t.reuseHydratedResultsOnRefresh(changedScope);
                  // The negative probes clear the internal snapshot markers,
                  // but must not revoke the existing verified in-flight refresh.
                  auth.resultsPage=originalResultsPage;
                  return {sameRevisionNoReload,safeOldRows,noLoading,bootWork,coldRefreshCalls,
                    revoked,deniedEmpty:denied.results.length===0,
                    scopeReused,scopeEmpty:changedScope.results.length===0};
                }""")
                assert stale_view == {
                    "sameRevisionNoReload": True, "safeOldRows": True, "noLoading": True, "coldRefreshCalls": 0,
                    "bootWork": {"navigation": 1, "markets": 1, "preview": 1},
                    "revoked": False, "deniedEmpty": True,
                    "scopeReused": False, "scopeEmpty": True,
                }, (width, stale_view)
                page.wait_for_function("window.staleRefreshCalls === 1")
                page.evaluate("window.resolveStaleRefresh()")
                page.wait_for_function(
                    "window.lazyResultsTest.state.feed.results_boot_partial === false",
                    timeout=10000,
                )
                after_swap=page.evaluate("""() => ({
                  ids:window.lazyResultsTest.state.feed.results.map(row=>row.event_id),
                  stale:window.lazyResultsTest.state.feed.results_stale_full_ready,
                  spinner:document.getElementById('routePanel').textContent.includes('Načítavam úplnú históriu')
                })""")
                assert after_swap == {
                    "ids":["today","recent","history","newly-settled"],
                    "stale":False,"spinner":False,
                }, (width, after_swap)
                # Returning to the same authorized Results screen must reuse
                # the calculated markup. A changed filter or entitlement must
                # recompute from the current ledger (never reuse private HTML).
                memo = page.evaluate("""() => {
                  const t=window.lazyResultsTest,s=t.state;
                  s.resultsFilters.window='all';
                  t.setRoute('results',false);
                  t.setRoute('predictions',false);
                  window.lazyResultsFilterCalls=0;
                  const before=t.resultsMemoState();
                  t.setRoute('results',false);
                  const sameView={filterCalls:window.lazyResultsFilterCalls,
                    hits:t.resultsMemoState()?.hits-before.hits,
                    rows:document.querySelectorAll('#routePanel .results-table tbody tr').length};
                  s.resultsFilters.window='90';
                  window.lazyResultsFilterCalls=0;
                  t.setRoute('results',false);
                  const changedView={filterCalls:window.lazyResultsFilterCalls,
                    hits:t.resultsMemoState()?.hits};
                  const originalEntitlements=s.feed.entitlements;
                  const originalKey=t.resultKey();
                  s.feed.entitlements={...originalEntitlements,result_categories:['value']};
                  const permissionKey=t.resultKey();
                  s.feed.entitlements=originalEntitlements;
                  return {sameView,changedView,permissionGuard:originalKey!==permissionKey};
                }""")
                assert memo["sameView"]["filterCalls"] == 0, (width, memo)
                assert memo["sameView"]["hits"] == 1, (width, memo)
                assert memo["sameView"]["rows"] > 0, (width, memo)
                assert memo["changedView"]["filterCalls"] == 1, (width, memo)
                assert memo["changedView"]["hits"] == 0, (width, memo)
                assert memo["permissionGuard"] is True, (width, memo)
                assert hydrated["overflow"] <= 2, (width, hydrated["overflow"])
                assert not errors, (width, errors)
                context.close()
            finally:
                browser.close()
    print("BlinQ Today-only background, on-demand 30/full, and session-safe reuse: PASS")


if __name__ == "__main__":
    main()
