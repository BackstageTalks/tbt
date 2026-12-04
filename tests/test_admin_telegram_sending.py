"""Offline Admin flow for independently saved Telegram delivery switches."""
from __future__ import annotations

from copy import deepcopy
import json
import os
from pathlib import Path
import shutil
import subprocess
from urllib.parse import urlparse

import pytest

from tbt.services.admin_storage import ui_config_revision, validate_ui_config


OFFER = "offer_sending_enabled"
RESULTS = "results_sending_enabled"
ROOT = Path(__file__).resolve().parents[1]


def config():
    return json.loads((ROOT / "web/ui-config.json").read_text(encoding="utf-8"))


@pytest.mark.parametrize("flags", [{}, {OFFER: False}, {RESULTS: False},
                                  {OFFER: False, RESULTS: False}, {OFFER: True, RESULTS: True}])
def test_admin_storage_preserves_independent_telegram_flags(flags):
    original = config()
    original["telegram_bot"].update(flags)
    bot = validate_ui_config(original)["telegram_bot"]
    assert {key: bot[key] for key in (OFFER, RESULTS) if key in bot} == flags
    assert bot["enabled"] is False and bot["results_enabled"] is False


@pytest.mark.parametrize("key", [OFFER, RESULTS])
@pytest.mark.parametrize("value", [None, "false", 1])
def test_admin_storage_rejects_malformed_telegram_flags(key, value):
    original = config()
    original["telegram_bot"][key] = value
    with pytest.raises(ValueError, match=f"Invalid Telegram flag {key}"):
        validate_ui_config(original)


def test_admin_telegram_sending_uses_scoped_write_and_independent_readback():
    node = shutil.which("node")
    if not node:
        pytest.skip("Node is needed for offline Admin JS contract")
    test = r'''
      const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict');
      const source=fs.readFileSync('web/app.js','utf8');
      const functions=source.slice(source.indexOf('  const TELEGRAM_SENDING_FIELDS='),source.indexOf('  function tgBotConfig()'))+
        source.slice(source.indexOf('  function copyTelegramSendingFlags('),source.indexOf('  async function publishUiConfigCore('));
      const fields=['offer_sending_enabled','results_sending_enabled'];
      const remote={schema:2,hero_banner:{still:'here'},telegram_bot:{enabled:false}};
      const state={ui:{schema:2,telegram_bot:{enabled:false}},uiPublishedRevision:'a'.repeat(64)};
      const report={storage_available:true,runtime_configured:false,config_revision:state.uiPublishedRevision,config:remote};
      let writes=0,readbackBroken=false;
      const context={state,clone:structuredClone,showStatus:()=>{},rerenderAdmin:()=>{},
        getJSON:async url=>url.includes('readback')&&readbackBroken?{...report,config_revision:'d'.repeat(64)}:report,
        BlinqAuth:{adminSaveUiConfig:async (payload,revision)=>{
          assert.equal(revision,report.config_revision);assert.deepEqual(payload.hero_banner,remote.hero_banner);
          assert.equal(payload.telegram_bot.enabled,false);
          report.config=payload;report.runtime_configured=true;report.config_revision=(++writes+'').repeat(64);
          return {saved:true,config_revision:report.config_revision};}},
      };
      vm.runInNewContext(functions+';globalThis.f={verifiedTelegramSending,publishTelegramSending}',context);
      (async()=>{
        const {verifiedTelegramSending:read,publishTelegramSending:publish}=context.f;
        state.telegramSendingPublished=read(report);
        assert.ok(fields.every(key=>state.telegramSendingPublished[key]===true));
        assert.equal(read({...report,config:{...remote,telegram_bot:{[fields[0]]:'false'}}}),null);
        for(const [key,value] of [[fields[0],false],[fields[1],false],[fields[0],true],[fields[1],true]]){
          state.telegramSendingDraft={[key]:value};assert.equal(await publish(),true);
          assert.equal(report.config.telegram_bot[key],value);
        }
        assert.equal(writes,4);
        report.storage_available=false;state.telegramSendingDraft={[fields[0]]:false};
        assert.equal(await publish(),false);assert.equal(writes,4);
        report.storage_available=true;readbackBroken=true;
        assert.equal(await publish(),false);assert.equal(writes,5);
        assert.equal(state.telegramSendingPublished,null);
      })().catch(error=>{console.error(error);process.exitCode=1;});
    '''
    subprocess.run([node, "-e", test], cwd=ROOT, check=True, timeout=15)


def test_admin_telegram_sending_browser():
    pw = pytest.importorskip("playwright.sync_api")
    from browser_runtime_r43 import ORIGIN, WEB, static_route

    origin_host = urlparse(ORIGIN).netloc
    source = (WEB / "app.js").read_text(encoding="utf-8")
    boot = "  boot();"
    assert source.count(boot) == 1
    app = source.replace(boot, """
      window.appTest={state,copyTelegramSendingFlags,mount(configResponse){
        state.ui=clone(configResponse.config);state.uiSource=clone(state.ui);
        state.route='admin';state.adminTab='tgbot';state.uiStorageAvailable=configResponse.storage_available;
        state.uiPublishedRevision=configResponse.config_revision;
        state.telegramSendingPublished=verifiedTelegramSending(configResponse);
        state.telegramSendingRuntime=configResponse.runtime_configured===true;
        document.querySelectorAll('dialog[open]').forEach(dialog=>dialog.close());
        for(const id of ['bootSplash','cookieConsent'])document.getElementById(id)?.remove();
        for(const id of ['appShell','routePanel'])document.getElementById(id).hidden=false;
        window.BlinqAuth.adminSaveUiConfig=async (config, revision)=>{
          const response=await fetch('/api/v1/admin/ui-config', {method:'PUT',
            headers:{'Content-Type':'application/json','x-blinq-ui-revision':revision},body:JSON.stringify(config)});
          return await response.json();
        };
        rerenderAdmin();
      }};
    """)
    original = config()
    remote = deepcopy(original)
    writes = []
    controls = {"runtime": False, "healthy": True, "readback_mismatch": False}

    def snapshot(*, readback=False):
        data = deepcopy(remote)
        revision = ui_config_revision(data if controls["runtime"] else {})
        if readback and controls["readback_mismatch"]:
            revision = "d" * 64
        return {"storage_available": controls["healthy"], "runtime_configured": controls["runtime"],
                "config_revision": revision, "config": data}

    def route_request(route):
        nonlocal remote
        url = urlparse(route.request.url)
        if url.netloc != origin_host:
            return route.abort()
        if url.path == "/app.js":
            return route.fulfill(content_type="application/javascript", body=app)
        if url.path == "/api/v1/admin/ui-config":
            assert route.request.method == "PUT"
            assert route.request.headers.get("x-blinq-ui-revision") == snapshot()["config_revision"]
            remote = validate_ui_config(route.request.post_data_json)
            controls["runtime"] = True
            writes.append(deepcopy(remote))
            return route.fulfill(json={"saved": True, "config_revision": snapshot()["config_revision"]})
        if url.path == "/api/v1/ui-config":
            return route.fulfill(json=snapshot(readback="telegram_sending_readback" in url.query))
        return static_route(route)

    with pw.sync_playwright() as playwright:
        executable = os.getenv("BLINQ_BROWSER") or playwright.chromium.executable_path
        if not Path(executable).is_file():
            pytest.skip("offline Playwright Chromium executable not installed")
        browser = playwright.chromium.launch(headless=True, executable_path=executable)
        page = browser.new_page(viewport={"width": 390, "height": 900})
        page.route("**/*", route_request)
        page.goto(ORIGIN + "/index.html?lang=sk", wait_until="domcontentloaded")
        page.evaluate("data=>appTest.mount(data)", snapshot())
        offer = page.get_by_role("checkbox", name="Posielať ponuku", exact=True)
        results = page.get_by_role("checkbox", name="Posielať výsledky", exact=True)
        save = page.get_by_role("button", name="Uložiť odosielanie")
        pw.expect(offer).to_be_checked()
        pw.expect(results).to_be_checked()
        pw.expect(save).to_be_disabled()
        for checkbox, state, expected in (
            (offer, False, {OFFER: False}), (results, False, {OFFER: False, RESULTS: False}),
            (offer, True, {OFFER: True, RESULTS: False}), (results, True, {OFFER: True, RESULTS: True}),
        ):
            checkbox.set_checked(state)
            assert page.evaluate("Object.keys(appTest.state.telegramSendingDraft).length") == 1
            pw.expect(save).to_be_enabled()
            save.click()
            pw.expect(page.locator("#statusBanner")).to_have_text("Odosielanie bolo uložené a overené.")
            pw.expect(save).to_be_disabled()
            assert {k: remote["telegram_bot"][k] for k in (OFFER, RESULTS) if k in remote["telegram_bot"]} == expected
            assert remote["hero_banner"] == original["hero_banner"]
            assert remote.get("telegram_groups") == original.get("telegram_groups")
            assert remote["telegram_bot"]["enabled"] is False
        assert len(writes) == 4
        # A stale generic snapshot cannot lift one stop or inject a newly introduced flag.
        assert page.evaluate('''() => {
          const draft={telegram_bot:{offer_sending_enabled:true,results_sending_enabled:false,layout:'separate'}};
          appTest.copyTelegramSendingFlags(draft,{telegram_bot:{offer_sending_enabled:false}});
          return draft.telegram_bot;
        }''') == {OFFER: False, "layout": "separate"}
        offer.uncheck()
        controls["healthy"] = False
        save.click()
        pw.expect(page.locator("#statusBanner")).to_contain_text("nedajú overiť")
        assert len(writes) == 4
        controls.update(healthy=True, readback_mismatch=True)
        save.click()
        pw.expect(page.locator("#statusBanner")).to_contain_text("uložený stav sa nepotvrdil")
        pw.expect(offer).to_be_disabled()
        pw.expect(results).to_be_disabled()
        assert len(writes) == 5
        browser.close()
