"""Real Chromium coverage for the Accounts hierarchy and shared console presentation."""
from pathlib import Path
import os
from urllib.parse import urlparse

from playwright.sync_api import expect, sync_playwright

from browser_runtime_r43 import ORIGIN, WEB, browser_path, static_route


def route_request(route):
    if urlparse(route.request.url).path != "/app.js":
        return static_route(route)
    source = (WEB / "app.js").read_text(encoding="utf-8")
    marker = "  boot();"
    assert source.count(marker) == 1
    route.fulfill(content_type="application/javascript", body=source.replace(
        marker, "  window.accountsFooterHarness={state,renderAdminRoute,wireAdmin};\n" + marker,
    ))


def screenshot(locator, filename):
    output = os.getenv("BLINQ_SCREENSHOTS")
    if output:
        folder = Path(output)
        folder.mkdir(parents=True, exist_ok=True)
        locator.screenshot(path=str(folder / filename))


def check_admin(page, width):
    page.evaluate("""() => {
      const h=accountsFooterHarness, s=h.state;
      const shell=document.getElementById('appShell'), host=document.getElementById('routePanel');
      document.body.classList.remove('blinq-home');
      document.body.classList.add('blinq-admin');
      shell.hidden=false;host.hidden=false;
      s.route='admin';s.adminTab='accounts';
      s.adminUsersLoading=false;s.adminUsersError='';
      const account={id:'synthetic-account',email:'account@example.test',telegram_nick:'@Fixture',
                     role:'user',plan:'rookie',status:'active'};
      s.adminUsers=[account];s.adminSelectedUser=account;
      window.fixtureWrites=[];
      window.BlinqAuth.adminUpdateUserProfile=async(id,payload)=>{
        fixtureWrites.push(['profile',id,payload]);Object.assign(account,payload);return account;
      };
      window.BlinqAuth.adminUpdateAccess=async(id,payload)=>{
        fixtureWrites.push(['access',id,payload]);Object.assign(account,payload);return account;
      };
      window.BlinqAuth.adminSaveUiConfig=async()=>{fixtureWrites.push(['publish']);throw Error('Forbidden fixture path')};
      host.innerHTML=h.renderAdminRoute();h.wireAdmin();
    }""")
    console = page.locator(".admin-console-accounts")
    expect(console.locator(".admin-workarea-head h2")).to_have_text("Účty")
    expect(console.locator(".admin-workarea-head > div > small")).to_have_count(0)
    expect(console.get_by_role("heading", name="Správa účtov")).to_have_count(0)
    expect(console.locator('[data-admin-action="publish-config"]')).to_have_count(0)
    heading = console.locator(".admin-workarea-head")
    assert heading.bounding_box()["height"] <= 90, (width, heading.bounding_box())
    expect(console.get_by_role("button", name="Obnoviť", exact=True)).to_be_visible()
    help_button = console.get_by_role("button", name="Nápoveda: kde čo nastavím")
    expect(help_button).to_have_text("Nápoveda")
    expect(help_button).to_have_attribute("aria-expanded", "false")
    expect(console.locator("#adminGuidePanel")).to_have_count(0)
    # Help must not repaint the form or lose a draft edit/keyboard focus.
    email = console.locator("#adminUserEmail")
    email.fill("updated@example.test")
    help_button.focus()
    page.keyboard.press("Enter")
    expect(help_button).to_be_focused()
    expect(help_button).to_have_attribute("aria-controls", "adminGuidePanel")
    expect(help_button).to_have_attribute("aria-expanded", "true")
    expect(console.get_by_role("region", name="Mapa administrácie")).to_be_visible()
    expect(email).to_have_value("updated@example.test")
    page.keyboard.press("Space")
    expect(console.locator("#adminGuidePanel")).to_have_count(0)
    expect(help_button).to_be_focused()
    save = console.get_by_role("button", name="Uložiť zmeny účtu")
    expect(save).to_have_accessible_description("Ukladá zmeny iba pre tento účet.")
    assert save.bounding_box()["height"] >= 44
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1")
    screenshot(console.locator(".admin-workarea-head"), f"account-header-{width}.png")
    screenshot(console.locator(".admin-user-savebar"), f"account-save-{width}.png")
    save.click()
    expect(console.get_by_role("status")).to_have_text("Účet bol uložený.")
    assert page.evaluate("fixtureWrites") == [
        ["profile", "synthetic-account", {"email": "updated@example.test", "telegram_nick": "@Fixture"}],
        ["access", "synthetic-account", {"role": "user", "plan": "rookie", "status": "active", "expires_at": None}],
    ]
    print(f"PASS Accounts heading, compact help, preserved edit and account-only save at {width}px")


def check_shared_sections(page, width):
    checked = page.evaluate("""() => {
      const expectedActions={layout:'publish-config',panel:'publish-config',ttpage:'publish-config',ttkpi:'publish-config',levels:'publish-config',banners:'publish-config',
                             dashboard:'publish-config',tgbot:'publish-config',
                             telegram:'tg-publish',offer:'offer-save'};
      const h=accountsFooterHarness, s=h.state;
      const tabs=['accounts','projects','levels','dashboard','offer','pickdiagnostics','shadow','testresults',
        'dataexport','monthlyresults','layout','panel','ttpage','ttkpi','banners','telegram','tgbot','insights','calibration','system'];
      const host=document.getElementById('routePanel');
      return tabs.map(tab=>{
        s.adminTab=tab;s.adminGuideOpen=false;host.innerHTML=h.renderAdminRoute();
        const head=host.querySelector('.admin-workarea-head');
        const title=head.querySelector('h2').textContent.trim();
        const same=[...host.querySelectorAll('h2,h3')].filter(el=>el.textContent.trim()===title).length;
        const actionNames=[...host.querySelectorAll('[data-admin-action="publish-config"],[data-admin-action="tg-publish"],[data-admin-action="offer-save"]')].map(el=>el.dataset.adminAction);
        return {tab,title,same,headings:head.querySelectorAll('h2').length,eyebrows:head.querySelectorAll('small').length,
          help:head.querySelector('[data-admin-guide-toggle]')?.getAttribute('aria-expanded'),actionNames,
          expected:expectedActions[tab]||'',picker:host.querySelector('[data-admin-tab-select]').value};
      });
    }""")
    for section in checked:
        assert section["title"] and section["headings"] == 1 and section["eyebrows"] == 0, (width, section)
        assert section["same"] == 1 and section["help"] == "false" and section["picker"] == section["tab"], (width, section)
        assert section["actionNames"] == ([section["expected"]] if section["expected"] else []), (width, section)
    print(f"PASS shared heading, one help and scoped action across {len(checked)} sections at {width}px")


def main():
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True, executable_path=os.getenv("BLINQ_BROWSER") or browser_path())
        try:
            for width in (320, 390, 1440):
                page = browser.new_page(viewport={"width": width, "height": 900})
                errors = []
                page.on("pageerror", lambda error: errors.append(str(error)))
                page.route("**/*", route_request)
                page.goto(ORIGIN + "/index.html?lang=sk", wait_until="networkidle")
                page.wait_for_function("window.accountsFooterHarness && accountsFooterHarness.state.ui")
                page.evaluate("""() => {
                  document.querySelector('#bootSplash')?.remove();
                  document.querySelector('#cookieConsent')?.remove();
                  document.querySelectorAll('dialog[open]').forEach(dialog=>dialog.close());
                }""")
                check_admin(page, width)
                # The saved-account rerender must finish before changing the test route.
                page.wait_for_function("document.querySelector('#adminUserMessage')?.textContent === ''")
                check_shared_sections(page, width)
                assert not errors, (width, errors)
                page.close()
        finally:
            browser.close()


if __name__ == "__main__":
    main()
