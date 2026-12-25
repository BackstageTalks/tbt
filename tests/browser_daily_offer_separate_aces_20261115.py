"""Chromium acceptance: independent today's TOP, ESÁ and VIAC ES cards on mobile/desktop.

Synthetic already-authorized feed, no provider calls or account mutations.
The same browser source, market authenticity guard and Daily Hub DOM are used.
"""
from __future__ import annotations

import os
from pathlib import Path
from urllib.parse import urlparse

from playwright.sync_api import sync_playwright
from browser_runtime_r43 import ORIGIN, WEB, browser_path, static_route


def route_request(route):
    if urlparse(route.request.url).path == "/app.js":
        source = (WEB / "app.js").read_text(encoding="utf-8")
        assert source.count("  boot();") == 1
        route.fulfill(
            content_type="application/javascript",
            body=source.replace(
                "  boot();",
                "  window.blinqOfferTest={state,renderDailyHub,dailyHubRows,marketRows,hubNumberHtml,localAceOuModelBand,lcopy,stableAceDisplayOdds,normalizeFeedAceOdds,aceProjectionDetailHtml};\n  boot();",
            ),
        )
    else:
        static_route(route)


CHECK = r"""() => {
  const {state:s,renderDailyHub,dailyHubRows}=window.blinqOfferTest;
  document.querySelector('#bootSplash')?.remove();
  document.querySelector('#cookieConsent')?.remove();
  document.querySelector('#appShell').hidden=false;
  document.querySelector('#predictionsView').hidden=false;
  document.querySelector('#routePanel').hidden=true;
  s.previewPlan=null;
  s.dashboardSearch='';
  s.dailyHubTournament='';
  const schedule='2026-11-15T16:00:00Z';
  const player1={id:'A',name:'Alpha',rank:50};
  const player2={id:'B',name:'Beta',rank:250};
  const base={scheduled_at:schedule,tour:'ATP',tournament:'ATP test',
    surface:'hard',player1,player2,selection_id:'A',selection:'Alpha',
    pick:'Alpha',winner_id:'A'};
  const todayTop=(id,p)=>({...base,event_id:id,market:'match_winner',
    odds:1.65,blinq_probability:p,probability:p,
    betting:{market:'match_winner',odds:1.65,selection_id:'A',selection:'Alpha',
      betting_day:'2026-11-15'}});
  const top=[todayTop('top1',.79),todayTop('top2',.74)];
  const ace={...base,event_id:'ace',market:'aces',price_status:'projection_only',
    price_contract:'player_total_ou',odds:null,
    projection_model:'ace-count-projection-v4',
    projection:8.1,opponent_projection:3.4,projection_confidence:.78};
  const conf=.78,statOdds=Math.round((1.70-.20*(conf-.60)/.33+1e-10)*100)/100;
  const more={...base,event_id:'most-aces',market:'most_aces',
    price_contract:'player_superiority',price_status:'priced_projection',
    odds:statOdds,odds_source:'blinq_statistical',
    price_basis:'blinq_user_most_aces_confidence_band_v1',
    odds_contract_version:'most_aces_local_statistical_v1',
    provider_id:null,captured_at:null,market_line:null,ou_side:null,
    projection_model:'ace-count-projection-v4',
    projection:8.1,opponent_projection:3.4,projection_confidence:conf};
  const allSection=(n)=>({visible_picks:'ALL',blur_remaining:false,
    enabled:true,see_all:true,returned:n,total:n,
    locked_count:0,display_state:'active',slot_states:[]});
  s.feed={account:{plan:'admin',is_admin:true,status:'active'},ready:true,
    daily_picks:top,top_daily_picks:top,prime_picks:[],value_picks:[],
    ace_picks:[ace,more],doubles_picks:[],sg_picks:[],upcoming:[],results:[],
    entitlements:{plan:'admin',sections:{
      daily:allSection(2),ace:allSection(1),ace_winner:allSection(1),
      value:allSection(0),prime:allSection(0)}}};
  const expected={daily:2,ace:1,ace_winner:1,value:0};
  const found={};
  for(const [tab,count] of Object.entries(expected)){
    s.dailyHubTab=tab;
    renderDailyHub();
    const cards=[...document.querySelectorAll('#dailyHubBody tr[data-hub-event]')];
    if(cards.length!==count)throw Error(tab+': cards '+cards.length+' vs '+count);
    if(!document.querySelector('#dailyHubTabs [data-daily-hub-tab="'+tab+'"]'))
      throw Error('Separate Daily Hub tab missing: '+tab);
    found[tab]=cards.map(x=>x.getAttribute('data-hub-event'));
  }
  if(found.ace[0]===found.ace_winner[0])throw Error('VIAC ES was merged into ESÁ');
  if(!found.ace[0]?.includes('ace') || !found.ace_winner[0]?.includes('most-aces'))
    throw Error('Distinct ESÁ / VIAC ES event disappeared');
  // The client must never re-add the second TOP or the premium projections
  // after the server has redacted a ROOKIE offer to a single authorized row.
  s.feed.account={plan:'rookie',status:'active'};
  s.feed.daily_picks=[top[0]];
  s.feed.top_daily_picks=[top[0]];
  s.feed.ace_picks=[];
  const rookie={visible_picks:1,blur_remaining:true,enabled:true,see_all:false,
    returned:1,total:2,locked_count:1,
    display_state:'active',slot_states:['active','blurred']};
  s.feed.entitlements={plan:'rookie',sections:{
    daily:rookie,
    ace:{...allSection(0),visible_picks:0},
    ace_winner:{...allSection(0),visible_picks:0}
  }};
  s.dailyHubTab='daily';renderDailyHub();
  if(dailyHubRows('daily').length!==1
     || document.querySelectorAll('#dailyHubBody tr[data-hub-event]').length!==1)
     throw Error('ROOKIE gained unauthorized TOP cards');
  if(dailyHubRows('ace').length!==0||dailyHubRows('ace_winner').length!==0)
     throw Error('ROOKIE gained unauthorized ESÁ / VIAC ES');
  return found;
}"""



ACE_VISUAL_CHECK = r"""() => {
  const t=window.blinqOfferTest,s=t.state;
  const base={event_id:'synthetic-local-ace-ui',scheduled_at:'2026-11-15T16:00:00Z',tour:'ATP',tournament:'ITF synthetic test',surface:'clay',
    player1:{id:'A',name:'Synthetic Player Alpha'},player2:{id:'B',name:'Synthetic Player Beta'},selection_id:'A',
    pick:'Synthetic Player Alpha Over 1.5 Aces',selection:'Synthetic Player Alpha Over 1.5 Aces',market:'aces',
    price_status:'projection_only',price_contract:'player_total_ou',market_line:1.5,ou_side:'over',
    local_ou_line_basis:'model_projection_min_gt_1_ace_v2',odds:null,projection_model:'ace-count-projection-v4',
    projection:2.71,opponent_projection:1.3,projection_confidence:.745,projection_scope:'player',projection_metric:'aces',
    projection_subject:'Synthetic Player Alpha',projection_samples:{player1:25,player2:30},data_depth:.95};
  const allSection={visible_picks:'ALL',blur_remaining:false,enabled:true,see_all:true,returned:1,total:1,locked_count:0,display_state:'active',slot_states:[]};
  s.feed={account:{plan:'legend',status:'active'},ready:true,daily_picks:[],top_daily_picks:[],prime_picks:[],value_picks:[],
    ace_picks:[base],doubles_picks:[],sg_picks:[],upcoming:[],results:[],entitlements:{plan:'legend',sections:{ace:allSection}}};
  s.dailyHubTab='ace';t.normalizeFeedAceOdds(s.feed);t.renderDailyHub();
  const card=document.querySelector('#dailyHubBody tr[data-hub-event="synthetic-local-ace-ui"]');
  if(!card)throw Error('Missing local Aces fixture row');
  const cell=card.querySelector('td.hub-odds');const num=cell?.querySelector('strong'),label=cell?.querySelector('small');
  if(!cell||!num||!label)throw Error('Missing local Aces price cell or label');
  if(document.body.classList.contains('blinq-admin')||document.body.classList.contains('bqm-enabled')!==(innerWidth<=900))throw Error('Wrong responsive member layout');
  const rr=cell.getBoundingClientRect(),nn=num.getBoundingClientRect(),ll=label.getBoundingClientRect(),cc=card.getBoundingClientRect();
  const expected=t.stableAceDisplayOdds(base).toFixed(2);
  if(num.innerText.trim()!==expected||label.textContent.trim()!=='BlinQ kurz'||!cell.innerText.toLowerCase().includes('blinq'))throw Error('Incorrect local Aces display: '+cell.innerText);
  if(rr.width<=0||nn.width<=0||ll.width<=0||ll.height<=0||getComputedStyle(label).display==='none'||getComputedStyle(label).visibility==='hidden')throw Error('Hidden local price or label');
  if(nn.left<rr.left-1||nn.right>rr.right+1||num.scrollWidth>cell.clientWidth+1||ll.left<rr.left-1||ll.right>rr.right+1||label.scrollWidth>cell.clientWidth+1||cc.left<0||cc.right>innerWidth+1)throw Error('Local price or label overflows its cell/card');
  if(base.odds!==null||base.price_status!=='projection_only')throw Error('Source price changed');
  if(!t.aceProjectionDetailHtml(base).includes('Modelové pásmo (nie kurz bookmakera)'))throw Error('Model range missing in Detail');
  const after=cell.innerHTML;
  const before=t.hubNumberHtml(t.localAceOuModelBand(base),t.lcopy('MODEL RANGE · No O/U price','MODELOVÉ PÁSMO · Bez O/U kurzu','MODELOVÉ PÁSMO · Bez O/U kurzu'));
  t.aceVisualEvidence={cell,after,before};
  return {width:window.innerWidth,expected,cellWidth:rr.width,numberWidth:nn.width};
}"""

def main():
    with sync_playwright() as pw:
        browser = pw.chromium.launch(
            headless=True, executable_path=os.getenv("BLINQ_BROWSER") or browser_path()
        )
        try:
            for width in (390, 1348, 1440):
                context = browser.new_context(viewport={"width": width, "height": 900})
                context.route("**/*", route_request)
                page = context.new_page()
                errors = []
                page.on("pageerror", lambda err: errors.append(str(err)))
                page.goto(ORIGIN + "/index.html?lang=sk", wait_until="networkidle")
                page.wait_for_function("window.blinqOfferTest?.state?.ui?.dashboard?.daily_hub")
                found = page.evaluate(CHECK)
                assert len(found["daily"]) == 2
                assert len(found["ace"]) == 1
                assert len(found["ace_winner"]) == 1
                page.evaluate("document.body.classList.remove('blinq-admin')")
                page.wait_for_function("document.body.classList.contains('bqm-enabled') === (window.innerWidth <= 900)")
                evidence=page.evaluate(ACE_VISUAL_CHECK)
                assert evidence["width"]==width
                screenshots=os.getenv("BLINQ_SCREENSHOTS")
                if screenshots:
                    dest=Path(screenshots)/"aces-local-odds"
                    dest.mkdir(parents=True,exist_ok=True)
                    card=page.locator('#dailyHubBody tr[data-hub-event="synthetic-local-ace-ui"]')
                    # A locator can have valid geometry under a modal. Close
                    # the login dialog only in this synthetic authorized fixture;
                    # verify actual paint/hit-testing before each screenshot.
                    page.evaluate("document.querySelector('#authDialog')?.close()")
                    card.scroll_into_view_if_needed()
                    def price_is_unobscured():
                        return page.evaluate("""() => {
                          const {cell}=window.blinqOfferTest.aceVisualEvidence;
                          const num=cell.querySelector('strong');
                          const r=num.getBoundingClientRect();
                          const hit=document.elementFromPoint(r.x+r.width/2,r.y+r.height/2);
                          return !document.querySelector('dialog[open]') && !!hit && cell.contains(hit);
                        }""")
                    # Same exact rendered synthetic row and CSS; only the
                    # previous price-cell markup is restored for before evidence.
                    page.evaluate("() => {const e=window.blinqOfferTest.aceVisualEvidence;e.cell.innerHTML=e.before;}")
                    assert price_is_unobscured(), (width, "before price hidden by overlay")
                    card.screenshot(path=str(dest/f"before-{width}.png"))
                    page.evaluate("() => {const e=window.blinqOfferTest.aceVisualEvidence;e.cell.innerHTML=e.after;}")
                    assert price_is_unobscured(), (width, "after price hidden by overlay")
                    card.screenshot(path=str(dest/f"after-{width}.png"))
                assert not errors, (width, errors)
                context.close()
        finally:
            browser.close()
    print("PASS today's TOP / ESÁ / VIAC ES DOM, mobile+desktop, admin+rookie boundaries")


if __name__ == "__main__":
    main()
