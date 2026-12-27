"""Offline account setting interaction; does not emulate OS push receipt."""
from pathlib import Path
import os
import subprocess
from urllib.parse import urlparse

from playwright.sync_api import sync_playwright
from browser_runtime_r43 import ORIGIN, WEB, browser_path, static_route


INIT = """() => {
  let pref={insights:false,match_reminders:false,reminder_this_device:false,lead_minutes:15};
  let ready=true, permission='default', subscription=null;
  window.reminderCalls=[];
  const registration={pushManager:{
    getSubscription:async()=>subscription,
    subscribe:async()=>{
      subscription={endpoint:'https://fcm.googleapis.com/fcm/send/mock-device',
                    toJSON(){return {endpoint:this.endpoint}},unsubscribe:async()=>true};
      return subscription;
    },
  }};
  Object.defineProperty(navigator,'serviceWorker',{configurable:true,value:{
    getRegistration:async()=>registration, register:async()=>registration, ready:Promise.resolve(registration),
  }});
  window.PushManager=function(){};
  window.Notification={
    get permission(){return permission;},requestPermission:async()=>{permission='granted';return permission;},
  };
  Object.assign(BlinqAuth,{
    pushConfig:async()=>({enabled:true,eligible:true,public_key:'YWJj',match_reminders:{ready,default_lead:15}}),
    pushPreferences:async()=>({...pref}),
    pushSubscribe:async(sub,opts)=>{reminderCalls.push(['save',opts]);pref={
      ...pref,match_reminders:true,reminder_this_device:true,lead_minutes:opts.lead_minutes
    };},
    pushUnsubscribe:async(endpoint,channel)=>{reminderCalls.push(['off',channel]);pref={
      ...pref,match_reminders:false,reminder_this_device:false
    };},
    pushReminderTest:async(endpoint)=>{reminderCalls.push(['test']);return {status:'accepted_by_push_service'};},
  });
  window.reminderFixture={setReady:value=>{ready=value;}};
  document.querySelectorAll('dialog[open]').forEach(x=>x.close());
  document.querySelector('#bootSplash')?.remove();
  document.querySelector('#cookieConsent')?.remove();
  document.querySelector('#appShell').hidden=false;
  reminderHarness.state.feed.account={id:'fixture',plan:'rookie',status:'active',email:'fixture@example.test'};
  reminderHarness.openAccountDialog();
}"""


def main():
    before_ref = os.getenv("BLINQ_REMINDERS_BASE")
    raw_before = subprocess.check_output(["git", "show", f"{before_ref}:web/app.js"], text=True) if before_ref else None
    dest = Path(os.getenv("BLINQ_REMINDERS_SCREENSHOTS", ".local-audit/screenshots"))
    dest.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True, executable_path=browser_path())
        try:
            def fixture(width, locale="sk", *, before=False, ios=False):
                context = browser.new_context(viewport={"width": width, "height": 900}, service_workers="block")
                if ios:
                    context.add_init_script("Object.defineProperty(navigator,'userAgent',{get:()=> 'iPhone'});")

                def route_handler(route):
                    if urlparse(route.request.url).path == "/app.js":
                        js = raw_before if before else (WEB / "app.js").read_text()
                        js = js.replace("  boot();", "  window.reminderHarness={state,openAccountDialog};\n  boot();")
                        route.fulfill(content_type="application/javascript", body=js)
                    else:
                        static_route(route)

                context.route("**/*", route_handler)
                page = context.new_page()
                errors = []
                page.on("pageerror", lambda e: errors.append(str(e)))
                page.goto(f"{ORIGIN}/index.html?lang={locale}", wait_until="networkidle")
                page.wait_for_function("window.reminderHarness && reminderHarness.state.ui")
                page.evaluate(INIT)
                return context, page, errors

            for width in (320, 390, 1440):
                if raw_before:
                    context, page, errors = fixture(width, before=True)
                    assert page.locator('#accountDialog').is_visible() and page.locator('[data-match-reminders]').count() == 0
                    page.locator('#accountDialog').screenshot(path=dest / f"before-{width}.png")
                    assert not errors, errors
                    context.close()
                context, page, errors = fixture(width)
                card = page.locator('#accountDialog [data-match-reminders]')
                page.locator('#accountTab-notify').click()
                toggle, times, test = [card.locator(f'[data-reminder-{name}]') for name in ('toggle','lead','test')]
                page.wait_for_function("!document.querySelector('[data-reminder-toggle]').disabled")
                assert not toggle.is_checked() and times.input_value() == "15" and test.is_disabled()
                assert times.locator('option').evaluate_all("(nodes)=>nodes.map(x=>x.value)") == ["0","15","30","60"]
                page.locator('#accountDialog').screenshot(path=dest / f"after-{width}.png")
                card.scroll_into_view_if_needed()
                card.screenshot(path=dest / f"after-controls-{width}.png")
                assert card.evaluate("(e)=>e.scrollWidth<=e.clientWidth+1"), width
                toggle.check()
                page.wait_for_function("reminderCalls[0]?.[1]?.lead_minutes===15")
                times.select_option("0")
                page.wait_for_function("reminderCalls[1]?.[1]?.lead_minutes===0")
                test.click()
                page.wait_for_function("reminderCalls[2]?.[0]==='test'")
                toggle.uncheck()
                page.wait_for_function("reminderCalls[3]?.[1]==='match_reminders'")
                assert test.is_disabled() and not errors, errors
                page.evaluate("reminderFixture.setReady(false);reminderHarness.openAccountDialog();")
                assert card.locator('[data-reminder-status]').get_by_text('Čaká na overený plánovač.').is_visible()
                assert card.locator('[data-reminder-toggle]').is_disabled()
                context.close()

            for lang, title in (("en", "Match reminders"), ("cz", "Upozornění na zápasy"),
                                ("de", "Spielerinnerungen"), ("pl", "Przypomnienia o meczach"),
                                ("hu", "Meccsemlékeztetők")):
                context, page, errors = fixture(390, locale=lang)
                page.locator('#accountTab-notify').click()
                assert page.get_by_role('switch', name=title).is_visible(), lang
                assert not errors, errors
                context.close()

            context, page, errors = fixture(390, ios=True)
            page.locator('#accountTab-notify').click()
            assert page.locator('[data-reminder-status]').get_by_text('Na iPhone/iPade s iOS 16.4+ pridaj BlinQ').is_visible()
            assert page.locator('[data-reminder-toggle]').is_disabled() and not errors, errors
            context.close()
        finally:
            browser.close()
    print("Match-reminder account controls: three Chromium widths, six languages, iOS Home Screen gate PASS")


if __name__ == "__main__":
    main()
