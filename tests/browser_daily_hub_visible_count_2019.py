"""#2019: tab badge = rendered unlocked rows; "Zobraziť viac" only below list when it reveals more."""
import os
from urllib.parse import urlparse

from playwright.sync_api import sync_playwright
from browser_runtime_r43 import WEB, ORIGIN, static_route, browser_path

SHOTS = os.getenv('BLINQ_SHOTS')


def route_request(route):
    if urlparse(route.request.url).path == '/app.js':
        source = (WEB / 'app.js').read_text(encoding='utf-8')
        source = source.replace('  boot();', '''
  window.countTest = {state, renderDailyHub, refreshTopPlanCta, renderAdminRoute, wireAdmin};
  boot();''')
        route.fulfill(content_type='application/javascript', body=source)
    else:
        static_route(route)


SCENARIO = '''(plan) => {
  const app=countTest, state=app.state;
  const row=i=>({event_id:'c-'+i,scheduled_at:new Date(Date.now()+3600000).toISOString(),surface:'hard',
    tournament:'Count Test',winner_id:'11',betting:{odds:1.8},
    player1:{id:'11',name:'Alpha '+i,probability:.7},player2:{id:'22',name:'Beta '+i,probability:.3}});
  const rows=Array.from({length:14},(_,i)=>row(i));
  let offer,ent;
  if(plan==='pro'){ // 1 of 5 visible, 4 locked placeholders
    offer=[rows[0]];ent={enabled:true,display_state:'active',selection_mode:'curated',visible_picks:1,returned:1,total:5,
      locked_count:4,see_all:false,blur_remaining:true,slot_states:['active','blurred','blurred','blurred','blurred']};
  }else{ // full access, 14 rows, preview 10
    offer=rows;ent={enabled:true,display_state:'active',selection_mode:'curated',visible_picks:14,returned:14,total:14,
      locked_count:0,see_all:true,blur_remaining:false,slot_states:Array(14).fill('active')};
  }
  state.previewPlan=null;
  state.feed={account:{status:'active',plan},daily_picks:offer,prime_picks:offer,value_picks:offer,
    entitlements:{plan,sections:{daily:ent,prime:ent,value:ent}}};
  state.ui=state.ui||state.uiSource;state.dashboardSearch='';state.dailyHubTournament='';
  state.dailyHubExpanded=false;state.dailyHubTab='daily';app.renderDailyHub();
  const badge=t=>document.querySelector('#dailyHubTabs [data-daily-hub-tab="'+t+'"] b')?.textContent.trim()||'';
  const shown=()=>document.querySelectorAll('#dailyHubBody tr[data-hub-event]').length;
  const more=document.querySelector('#dailyHubExpand');
  if(document.querySelector('.daily-toolbar #dailyHubExpand'))throw new Error('expand icon must not stay in the top bar');
  if(plan==='pro'){
    if(badge('daily')!=='1'||shown()!==1)throw new Error('PRO badge must be 1 (rendered), got '+badge('daily'));
    if(!more.hidden)throw new Error('no "show more" when nothing unlocked to add');
  }else{
    if(badge('daily')!=='10'||shown()!==10)throw new Error('collapsed badge must be 10, got '+badge('daily'));
    if(more.hidden||!/viac/i.test(more.textContent))throw new Error('"Zobraziť viac" must be visible');
    more.click();
    if(badge('daily')!=='14'||shown()!==14)throw new Error('expanded badge must be 14');
    if(more.hidden||!/menej/i.test(more.textContent))throw new Error('"Zobraziť menej" expected');
  }
  if(document.documentElement.scrollWidth>window.innerWidth+1)throw new Error('page overflows horizontally');
}'''


def quiet_tabs(page, width):
    """Phone: no heading above the categories, a chevron without a box, the tapped tab in the middle."""
    state = page.evaluate("""()=>{const h=document.querySelector('.daily-panel-head').getBoundingClientRect(),
      b=document.querySelector('#dailyHubMoreTabs'),c=getComputedStyle(b),r=b.getBoundingClientRect();
      return {head:[h.width,h.height],arrow:[r.width,r.height],hidden:b.hidden,border:c.borderTopWidth,bg:c.backgroundColor,image:c.backgroundImage};}""")
    assert max(state['head']) <= 1 and not state['hidden'], (width, state)
    assert state['arrow'][0] <= 28 and state['arrow'][1] >= 44, (width, state)
    assert (state['border'], state['bg'], state['image']) == ('0px', 'rgba(0, 0, 0, 0)', 'none'), (width, state)
    tabs = page.locator('#dailyHubTabs .daily-hub-tab:not(.is-locked)')
    middle = """()=>{const r=document.querySelector('#dailyHubTabs'),a=r.getBoundingClientRect(),t=r.querySelector('[aria-selected="true"]').getBoundingClientRect(),
      max=r.scrollWidth-r.clientWidth;return [t.left+t.width/2-a.left-a.width/2,r.scrollLeft<2||r.scrollLeft>max-2,t.left>=a.left-1&&t.right<=a.right+1];}"""
    for index in range(tabs.count()):
        tabs.nth(index).dispatch_event('click')
        page.wait_for_timeout(700)
        off, edge, visible = page.evaluate(middle)
        assert visible and (edge or abs(off) < 3), (width, index, off, edge)


def main():
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True, executable_path=os.getenv('BLINQ_BROWSER') or browser_path())
        try:
            for width in (320, 390, 1440):
                for plan in ('pro', 'elite'):
                    context = browser.new_context(viewport={'width': width, 'height': 900})
                    context.route('**/*', route_request)
                    page = context.new_page()
                    errors = []
                    page.on('pageerror', lambda e: errors.append(str(e)))
                    page.goto(ORIGIN + '/index.html?lang=sk', wait_until='networkidle')
                    page.wait_for_function('window.countTest && document.querySelector("#dailyHubHead")')
                    page.evaluate('''() => {document.querySelectorAll('dialog[open]').forEach(d=>d.close());
                      document.querySelector('#bootSplash')?.remove();document.querySelector('#cookieConsent')?.remove();
                      document.querySelector('#appShell').hidden=false;countTest.state.route='predictions';}''')
                    page.evaluate(SCENARIO, plan)
                    if width < 900:
                        quiet_tabs(page, width)
                    if SHOTS:
                        page.locator('#dailyHub').screenshot(path=f'{SHOTS}/hub-{plan}-{width}.png')
                    assert not errors, errors
                    context.close()
                    print(f'PASS #2019 badge/show-more {plan} {width}px')
        finally:
            browser.close()


if __name__ == '__main__':
    main()
