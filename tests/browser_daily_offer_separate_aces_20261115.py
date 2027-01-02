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
                """  window.blinqOfferTest={state,renderDailyHub,dailyHubRows,marketRows,hubNumberHtml,localAceOuModelBand,lcopy,stableAceDisplayOdds,normalizeFeedAceOdds,aceProjectionDetailHtml,
                    emptySportFixture:(sport,card,cache,pending=false)=>{
                      ttSelected=sport==='tt';hbSelected=sport==='hb';
                      if(sport==='tt'){ttView=card;ttViewChosen=true;ttCache=cache;ttPending=pending;ttUntil=Infinity;}
                      if(sport==='hb'){hbView=card;hbCache=cache;hbPending=pending;hbUntil=Infinity;}
                      if(sport==='tennis')state.dailyHubTab=card;
                      renderDailyHub();
                    }};
  boot();""",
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
  const real={price_status:'priced_projection',odds:1.8,captured_at:'2026-11-15T08:00:00Z',
    projection_model:'ace-count-projection-v4',projection:8.1,opponent_projection:3.4,projection_confidence:.78};
  const ace={...base,...real,event_id:'ace',market:'aces',price_contract:'player_total_ou',market_line:6.5,ou_side:'over',
    provider_id:2,odds_source:'propline',odds_bookmaker:'Example Book',odds_contract_version:'ace_df_real_api_v1'};
  const more={...base,...real,event_id:'most-aces',market:'most_aces',price_contract:'player_superiority',
    provider_id:1,odds_source:'rapidapi',odds_market_name:'Most aces'};
  const unpriced=[{...ace,event_id:'ace-own',odds:null,price_status:'projection_only',provider_id:null,captured_at:null,odds_source:null},
    {...more,event_id:'most-own',odds:1.59,provider_id:null,captured_at:null,odds_source:'blinq_statistical',
      price_basis:'blinq_user_most_aces_confidence_band_v1',odds_contract_version:'most_aces_local_statistical_v1'}];
  const allSection=(n)=>({visible_picks:'ALL',blur_remaining:false,
    enabled:true,see_all:true,returned:n,total:n,
    locked_count:0,display_state:'active',slot_states:[]});
  s.feed={account:{plan:'admin',is_admin:true,status:'active'},ready:true,
    daily_picks:top,top_daily_picks:top,prime_picks:[],value_picks:[],
    ace_picks:[...unpriced,ace,more],doubles_picks:[],sg_picks:[],upcoming:[],results:[],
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
    price_status:'priced_projection',price_contract:'player_total_ou',market_line:1.5,ou_side:'over',sk_books:['n','t','f'],
    provider_id:2,odds_source:'propline',odds_bookmaker:'Example Book',odds_contract_version:'ace_df_real_api_v1',
    captured_at:'2026-11-15T08:00:00Z',odds:1.65,projection_model:'ace-count-projection-v4',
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
  const expected='1.65';
  if(num.innerText.trim()!==expected||label.textContent.trim()!=='Kurz'||cell.innerText.toLowerCase().includes('blinq'))throw Error('Incorrect local Aces display: '+cell.innerText);
  if(rr.width<=0||nn.width<=0||ll.width<=0||ll.height<=0||getComputedStyle(label).display==='none'||getComputedStyle(label).visibility==='hidden')throw Error('Hidden local price or label');
  if(nn.left<rr.left-1||nn.right>rr.right+1||num.scrollWidth>cell.clientWidth+1||ll.left<rr.left-1||ll.right>rr.right+1||label.scrollWidth>cell.clientWidth+1||cc.left<0||cc.right>innerWidth+1)throw Error('Local price or label overflows its cell/card');
  if(base.odds!==1.65||base.price_status!=='priced_projection')throw Error('Source price changed');
  if(t.aceProjectionDetailHtml(base).includes('BlinQ kurz'))throw Error('Own price in Detail');
  const dots=cell.querySelector('.sk-marks').getBoundingClientRect();
  if(dots.bottom>ll.top+1&&dots.left<ll.right)throw Error('Dots overlap the label');
  const after=cell.innerHTML;
  const before=t.hubNumberHtml('1.65','Kurz');
  t.aceVisualEvidence={cell,after,before};
  return {width:window.innerWidth,expected,cellWidth:rr.width,numberWidth:nn.width};
}"""

# A single published-empty message across all sports. The checks exercise the
# actual Daily Hub renderer, not substitute HTML, and keep unavailable/access
# conditions visibly distinct from a genuinely empty authorized category.
EMPTY_COPY_CHECK = r"""() => {
  const t=window.blinqOfferTest,s=t.state,empty=document.querySelector('#dailyHubEmpty');
  document.querySelector('#authDialog')?.close();
  document.querySelector('#appShell').hidden=false;
  document.querySelector('#predictionsView').hidden=false;
  document.querySelector('#routePanel').hidden=true;
  s.route='predictions';s.previewPlan=null;s.dashboardSearch='';s.dailyHubTournament='';
  s.morningOfferPreparing=false;
  const tabs=['daily','prime','value','ace','ace_winner','double_faults','doubles','games','sets','see_all'];
  const all={visible_picks:'ALL',blur_remaining:false,enabled:true,see_all:true,
    returned:0,total:0,locked_count:0,display_state:'active',slot_states:[]};
  const members={legend:'all'};
  s.ui.dashboard.tt_hub={...s.ui.dashboard.tt_hub,access:{legend:true},
    tabs:{daily:{plans:members},winner:{plans:members},results:{plans:{legend:'hidden'}}}};
  s.ui.dashboard.handball_hub={...s.ui.dashboard.handball_hub,enabled:true,access:{legend:true},
    tabs:{daily:{plans:members},goals:{plans:members},results:{plans:{legend:'hidden'}}}};
  s.feed={account:{plan:'legend',status:'active'},ready:true,stale:false,
    daily_picks:[],top_daily_picks:[],prime_picks:[],value_picks:[],ace_picks:[],
    doubles_picks:[],sg_picks:[],upcoming:[],results:[],
    entitlements:{plan:'legend',sections:Object.fromEntries(tabs.map(id=>[id,{...all}]))}};
  const ttBoard={items:[],winners:[],locked:0,winners_locked:0,total:0};
  const hbBoard={cards:{daily:{items:[],locked:0},goals:{items:[],locked:0}},total:0};
  const generic='V tejto kategórii dnes nie sú vydané predikcie';
  const render=(sport,card,cache,pending=false)=>{t.emptySportFixture(sport,card,cache,pending);return empty.textContent.trim();};
  const assertText=(actual,expected,label)=>{
    if(empty.hidden||actual!==expected)throw Error(label+': '+actual+' expected '+expected);
  };
  const observed={};
  for(const tab of tabs){
    assertText(render('tennis',tab,null),generic,'tennis/'+tab);
    observed['tennis/'+tab]=empty.textContent;
  }
  for(const tab of ['daily','winner']){
    assertText(render('tt',tab,ttBoard),generic,'tt/'+tab);
    observed['tt/'+tab]=empty.textContent;
  }
  for(const tab of ['daily','goals']){
    assertText(render('hb',tab,hbBoard),generic,'hb/'+tab);
    observed['hb/'+tab]=empty.textContent;
  }
  assertText(render('tt','daily',ttBoard,true),'Načítavam TT…','tt/loading');
  assertText(render('tt','daily',null),'TT sa nepodarilo načítať.','tt/error');
  assertText(render('hb','daily',hbBoard,true),'Načítavam hádzanú…','hb/loading');
  assertText(render('hb','daily',null),'Hádzanú sa nepodarilo načítať.','hb/error');
  const noAccess='Pre tvoj level nie sú v tejto kategórii odomknuté predikcie.';
  s.ui.dashboard.tt_hub.tabs.daily.plans={legend:0};s.ui.dashboard.tt_hub.tabs.winner.plans={legend:0};
  assertText(render('tt','daily',ttBoard),noAccess,'tt/locked');
  s.ui.dashboard.tt_hub.tabs.daily.plans=members;s.ui.dashboard.tt_hub.tabs.winner.plans=members;
  s.ui.dashboard.handball_hub.tabs.daily.plans={legend:0};s.ui.dashboard.handball_hub.tabs.goals.plans={legend:0};
  assertText(render('hb','daily',hbBoard),noAccess,'hb/locked');
  s.ui.dashboard.handball_hub.tabs.daily.plans=members;s.ui.dashboard.handball_hub.tabs.goals.plans=members;
  render('tt','daily',{...ttBoard,locked:1});
  if(!empty.hidden||!document.querySelector('#dailyHubBody .hub-row-locked'))throw Error('TT locked row erased');
  render('hb','daily',{...hbBoard,cards:{...hbBoard.cards,daily:{items:[],locked:1}}});
  if(!empty.hidden||!document.querySelector('#dailyHubBody .hub-row-locked'))throw Error('HB locked row erased');
  s.morningOfferPreparing=true;
  assertText(render('tennis','value',null),'Pripravuje sa','tennis/preparing');
  s.morningOfferPreparing=false;
  s.feed.stale=true;
  const stale=render('tennis','value',null);
  if(stale===generic)throw Error('Stale feed confused with published empty');
  s.feed.stale=false;
  s.feed.entitlements.sections.value={...all,total:1};
  assertText(render('tennis','value',null),'Tvoj zahrnutý tip momentálne nie je dostupný v aktuálnej ponuke.','tennis/issued unavailable');
  s.feed.entitlements.sections.value={...all,visible_picks:0};
  assertText(render('tennis','value',null),noAccess,'tennis/locked');
  s.feed.entitlements.sections.value={...all};
  const pick={event_id:'synthetic-filter',scheduled_at:'2026-11-15T16:00:00Z',tour:'ATP',surface:'hard',
    player1:{id:'A',name:'Synthetic Alpha'},player2:{id:'B',name:'Synthetic Beta'},
    market:'match_winner',odds:1.65,pick:'Synthetic Alpha',probability:.79,blinq_probability:.79};
  s.feed.daily_picks=[pick];s.feed.entitlements.sections.daily={...all,total:1,returned:1};
  s.dashboardSearch='non-matching fixture';
  render('tennis','daily',null);
  if(empty.hidden||!empty.textContent.includes('Filter skryl všetky tipy')||!empty.querySelector('[data-daily-hub-reset]'))
    throw Error('Tennis filtered state lost');
  s.dashboardSearch='';s.feed.daily_picks=[];s.feed.entitlements.sections.daily={...all};
  t.emptyCopyVisual={render,ttBoard,hbBoard,generic};
  return observed;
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
                empty_messages=page.evaluate(EMPTY_COPY_CHECK)
                assert len(empty_messages)==14, (width,empty_messages)
                if screenshots:
                    dest=Path(screenshots)/"shared-empty-copy"
                    dest.mkdir(parents=True,exist_ok=True)
                    # Compare the same synthetic screen using the exact old and
                    # new copy. Old TT text represents the midday, empty TOP
                    # branch without available LOCKS; no clock changes.
                    for sport,card,before in (
                        ("tennis","value","Dnes bez VALUE tipu"),
                        ("tt","daily","Dnes zatiaľ nemáme TT tip s kurzom od 1,50."),
                        ("hb","daily","Dnes nemáme predikciu z hádzanej. Ligy sa nehrajú každý deň."),
                    ):
                        page.evaluate("""([sport,card])=>{
                            const e=window.blinqOfferTest.emptyCopyVisual;
                            e.render(sport,card,sport==='tt'?e.ttBoard:sport==='hb'?e.hbBoard:null);
                            document.querySelector('#authDialog')?.close();
                        }""",[sport,card])
                        message=page.locator("#dailyHubEmpty")
                        message.scroll_into_view_if_needed()
                        def message_is_unobscured():
                            return page.evaluate("""()=>{
                              const node=document.querySelector('#dailyHubEmpty');
                              const r=node.getBoundingClientRect();
                              const hit=document.elementFromPoint(r.x+r.width/2,r.y+r.height/2);
                              return !node.hidden && r.width>0 && r.height>0
                                && !document.querySelector('dialog[open]') && !!hit && node.contains(hit);
                            }""")
                        after=message.inner_text()
                        page.evaluate("(text)=>document.querySelector('#dailyHubEmpty').textContent=text",before)
                        assert message_is_unobscured(),(width,sport,"before copy obscured")
                        message.screenshot(path=str(dest/f"{sport}-before-{width}.png"))
                        page.evaluate("(text)=>document.querySelector('#dailyHubEmpty').textContent=text",after)
                        assert message_is_unobscured(),(width,sport,"after copy obscured")
                        message.screenshot(path=str(dest/f"{sport}-after-{width}.png"))
                assert not errors, (width, errors)
                context.close()
        finally:
            browser.close()
    print("PASS today's TOP / ESÁ / VIAC ES DOM, mobile+desktop, admin+rookie boundaries")


if __name__ == "__main__":
    main()
