"""Offline browser regressions for projection prices and membership interactions."""
import os
from urllib.parse import urlparse

from playwright.sync_api import sync_playwright
from browser_runtime_r43 import WEB, ORIGIN, static_route, browser_path


def route_request(route):
    if urlparse(route.request.url).path == '/app.js':
        source = (WEB / 'app.js').read_text(encoding='utf-8')
        source = source.replace('  boot();', '''
  window.accessTest = {state, dailyHubRow, renderDailyHub, showAccessHint, showUpgradePrompt, refreshTopPlanCta, dailyHubPredictionCountLabel};
  boot();''')
        route.fulfill(content_type='application/javascript', body=source)
    else:
        static_route(route)


def main():
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True, executable_path=os.getenv('BLINQ_BROWSER') or browser_path())
        try:
            for width in (1440, 390):
                context = browser.new_context(viewport={'width': width, 'height': 900})
                context.route('**/*', route_request)
                page = context.new_page()
                errors = []
                page.on('pageerror', lambda error: errors.append(str(error)))
                page.goto(ORIGIN + '/index.html?lang=sk', wait_until='networkidle')
                page.wait_for_function('window.accessTest && document.querySelector("#dailyHubHead")')
                page.evaluate('''() => {
                  document.querySelectorAll('dialog[open]').forEach(d=>d.close());
                  document.querySelector('#bootSplash')?.remove();
                  document.querySelector('#cookieConsent')?.remove();
                  document.querySelector('#appShell').hidden=false;
                  accessTest.state.route='predictions';
                  const fixture=document.createElement('div');
                  fixture.innerHTML='<button id="lockedFixture" data-upgrade-plan="elite" data-upgrade-section="SETS" style="position:fixed;left:40px;top:180px;z-index:210"><span>Locked</span></button><button id="otherFixture" style="position:fixed;left:40px;top:280px;z-index:210">Other</button>';
                  document.body.append(fixture);
                }''')
                trigger = page.locator('#lockedFixture')
                hint = page.locator('#accessHint')
                trigger.hover()
                page.wait_for_timeout(380)
                assert hint.is_visible()
                before = hint.bounding_box()
                page.locator('#accessHintUpgrade').hover()
                page.wait_for_timeout(420)
                assert hint.bounding_box() == before, 'CTA hover must not re-anchor its own hint'
                trigger.focus()
                page.locator('#accessHintUpgrade').focus()
                page.wait_for_timeout(250)
                assert hint.is_visible(), 'Focus transfer into the hint must not hide it'
                assert hint.bounding_box() == before, 'CTA focus must preserve anchor'
                page.keyboard.press('Enter')
                assert page.locator('#upgradeDialog').is_visible()
                assert not hint.is_visible()
                assert page.locator('#upgradeDialogClose').evaluate('(e)=>e===document.activeElement')
                page.wait_for_timeout(450)
                assert not hint.is_visible(), 'No pending hover timer may reopen the hint'
                page.keyboard.press('Escape')
                assert not page.locator('#upgradeDialog').is_visible()
                assert trigger.evaluate('(e)=>e===document.activeElement'), 'Return focus to original trigger'
                assert not hint.is_visible()
                trigger.click()
                assert hint.is_visible()
                page.keyboard.press('Escape')
                assert not hint.is_visible()
                # An already-open modal must keep its content and focused control.
                page.evaluate("accessTest.showUpgradePrompt('elite','SETS',true)")
                page.locator('#upgradeDialogClose').focus()
                page.evaluate("accessTest.showUpgradePrompt('pro','Other',true)")
                assert page.locator('#upgradeDialogClose').evaluate('(e)=>e===document.activeElement')
                assert 'GOLD' in page.locator('#upgradeDialogContent').inner_text()
                page.keyboard.press('Escape')
                # An expired member is offered free Bronze under Upgrade; an active one is not.
                back = page.locator('#upgradeDialog [data-free-return]')
                account = '''([plan,status,preview])=>{const s=accessTest.state;s.feed.account={plan,status,is_admin:Boolean(preview),role:preview?'admin':'user',email:'t@example.com'};s.previewPlan=preview||null;
                  window.freed=window.freed||0;BlinqAuth.reactivateFree=async()=>{window.freed++;s.feed.account.status='active';s.feed.account.plan='rookie';};
                  document.querySelector('#upgradeDialog').close();accessTest.showUpgradePrompt('pro','BlinQ Membership');}'''
                page.evaluate(account, ['rookie', 'active', None])
                assert back.count() == 0
                page.evaluate(account, ['admin', 'active', 'expired'])
                back.click()
                assert 'nič sa nezmenilo' in page.locator('[data-free-return-status]').inner_text() and page.evaluate('freed') == 0
                page.evaluate(account, ['expired', 'expired', None])
                assert 'Bronze' in back.inner_text() and 'EXPIRED' in page.locator('.upgrade-account-summary').inner_text()
                if os.getenv('BLINQ_SHOTS'):
                    page.screenshot(path=f"{os.environ['BLINQ_SHOTS']}/free-{width}.png")
                back.click()
                page.wait_for_function("window.freed===1&&!document.querySelector('#upgradeDialog').open")
                page.evaluate("accessTest.state.previewPlan=null")
                # The highest level extends instead of upgrading; a lifetime account or a missing link shows nothing.
                top = '''([status,url])=>{const s=accessTest.state;s.feed.account={plan:'goat',status,role:'user',email:'t@example.com',expires_at:status==='active'?new Date(Date.now()+40*864e5).toISOString():null};
                  s.ui.plans.goat={...s.ui.plans.goat,url};accessTest.refreshTopPlanCta();const b=document.querySelector('#topUpgradeButton');return [b.hidden,b.getAttribute('aria-label')];}'''
                assert page.evaluate(top, ['lifetime', 'https://pay.example/d'])[0]
                assert page.evaluate(top, ['active', ''])[0]
                page.evaluate("accessTest.state.ui.plans.goat.enabled=false")
                assert page.evaluate(top, ['active', 'https://pay.example/d'])[0]
                page.evaluate("accessTest.state.ui.plans.goat.enabled=true")
                assert page.evaluate(top, ['active', 'https://pay.example/d']) == [False, 'Predĺžiť']
                page.evaluate("accessTest.showUpgradePrompt('goat','BlinQ Membership')")
                cards = page.locator('#upgradeDialog .upgrade-tier-cta')
                assert cards.count() == 1 and 'Predĺžiť členstvo' in cards.inner_text() and cards.get_attribute('href') == 'https://pay.example/d'
                assert 'Zostáva' in page.locator('.upgrade-dialog-copy').inner_text()
                if os.getenv('BLINQ_SHOTS'):
                    page.screenshot(path=f"{os.environ['BLINQ_SHOTS']}/extend-{width}.png")
                page.keyboard.press('Escape')
                # Inspect the actual rendered SETS and mixed-table cells.
                page.evaluate('''() => {
                  const base={event_id:'sets-test',market:'sets',selection:'Under 2.5 Sets',projection:2.10,projection_unit:'sets',projection_confidence:.9,player1:{name:'A'},player2:{name:'B'}};
                  for(const tab of ['sets','see_all']){
                    for(const data of [{}, {odds:null}, {odds:0}, {odds:1}, {odds:'bad'}, {odds:Infinity}, {odds:true}, {betting:{odds:null}}, {match_winner_market:{player1_odds:1.8}}]){
                      const table=document.createElement('table');
                      table.innerHTML=accessTest.dailyHubRow({...base,_hub_source:'sets',...data},tab);
                      const cell=table.querySelector('.hub-odds');
                      if(!cell.textContent.includes('N/A'))throw new Error('Never show synthetic live odds: '+JSON.stringify(data));
                    }
                    for(const data of [{odds:1.87,price_status:'priced_projection',provider_id:1,captured_at:'2026-09-26T08:00:00Z'}]){
                      const table=document.createElement('table');table.innerHTML=accessTest.dailyHubRow({...base,_hub_source:'sets',...data},tab);
                      if(!table.querySelector('.hub-odds').textContent.includes('1.87'))throw new Error('Real selection odds must remain visible');
                      if(table.querySelector('.sk-marks'))throw new Error('An unmarked bookmaker must not gain the SK badge');
                    }
                  }
                  for(const tab of ['games','see_all']){
                    const table=document.createElement('table');
                    table.innerHTML=accessTest.dailyHubRow({...base,_hub_source:'games',market:'games',selection:'Under 24.5 Games',
                      odds:1.60,price_status:'priced_projection',provider_id:5,odds_source:'pulse_sk',
                      odds_bookmaker:'Tipsport',sk_books:['n'],captured_at:'2026-09-26T08:00:00Z'},tab);
                    document.body.append(table);
                    const cell=table.querySelector('.hub-odds'), marks=cell.querySelector('.sk-marks');
                    if(!marks||!cell.querySelector('strong').textContent.startsWith('1.60'))throw new Error('Dots must stay next to the price');
                    const colors=[...marks.children].map(i=>getComputedStyle(i).backgroundColor);
                    if(String(colors)!=='rgb(255, 146, 43),rgb(69, 157, 255)')throw new Error('Listed bookmakers need their dots: '+colors);
                    if(/Nik|Tipsport|Fortuna/.test(cell.outerHTML))throw new Error('A bookmaker name must not reach the page');
                    table.remove();
                  }
                }''')
                # Reproduce the FREE regression: the API returns one random
                # authorized pick at original offer slot 8, not slot 1.
                # The browser must render slot 8 and may not show "Requires FREE".
                page.evaluate('''() => {
                  const app=accessTest, state=app.state;
                  state.ui=state.ui||state.uiSource;
                  const slots=Array(10).fill('blurred');
                  slots[7]='active';
                  const entitlement={
                    visible_picks:1,returned:1,total:10,locked_count:9,
                    enabled:true,blur_remaining:true,see_all:false,
                    display_state:'active',selection_mode:'stable_random',
                    slot_states:slots,
                  };
                  const row={
                    event_id:'free-random-slot-8',_access_slot:7,
                    surface:'hard',tournament:'Regression Test',
                    scheduled_at:new Date(Date.now()+3600000).toISOString(),
                    winner_id:'11',betting:{odds:1.85},
                    player1:{id:'11',name:'Alpha',probability:.72},
                    player2:{id:'22',name:'Beta',probability:.28},
                  };
                  state.feed={
                    account:{status:'active',plan:'rookie'},
                    daily_picks:[row],prime_picks:[row],value_picks:[row],
                    entitlements:{plan:'rookie',sections:{
                      daily:entitlement,prime:entitlement,value:entitlement,
                    }},
                  };
                  state.dashboardSearch='';
                  state.dailyHubTournament='';
                  state.dailyHubExpanded=false;
                  for(const tab of ['daily','prime','value']){
                    state.dailyHubTab=tab;
                    app.renderDailyHub();
                    const active=document.querySelectorAll('#dailyHubBody tr[data-hub-event="free-random-slot-8"]');
                    if(active.length!==1)throw new Error(tab+': FREE slot #8 must be visible exactly once, got '+active.length);
                    const selfLocks=document.querySelectorAll('#dailyHubBody [data-upgrade-plan="rookie"]');
                    if(selfLocks.length)throw new Error(tab+': FREE user must not see a FREE upgrade paywall');
                    const firstLock=document.querySelector('#dailyHubBody tr.hub-row-locked');
                    if(firstLock&&firstLock.dataset.upgradePlan!=='pro'){
                      throw new Error(tab+': first unselected slot should unlock at PRO, not '+firstLock.dataset.upgradePlan);
                    }
                    const button=document.querySelector('#dailyHubTabs [data-daily-hub-tab="'+tab+'"]');
                    if(!button||button.classList.contains('is-locked'))throw new Error(tab+': included FREE tab must remain accessible');
                  }

                  // When the provider temporarily cannot return an allocated
                  // free pick, show a neutral availability message, never a
                  // nonsense "Requires FREE" upgrade prompt.
                  state.feed.prime_picks=[];
                  state.feed.entitlements.sections.prime={
                    ...entitlement,returned:0,locked_count:10,
                    slot_states:Array(10).fill('blurred'),
                  };
                  state.dailyHubTab='prime';
                  app.renderDailyHub();
                  if(document.querySelector('#dailyHubBody [data-upgrade-plan="rookie"]')){
                    throw new Error('Temporarily missing included pick cannot require FREE');
                  }
                  if(document.querySelector('#dailyHubTabs [data-daily-hub-tab="prime"].is-locked')){
                    throw new Error('FREE account must not be locked out of its included category');
                  }
                  if(!document.querySelector('#dailyHubEmpty')?.textContent.includes('zahrnutý tip')){
                    throw new Error('Missing included pick needs an availability explanation');
                  }
                }''')
                # Real desktop/mobile DOM: ELITE retains server-authorized
                # count 3 and original pick positions #6/#13/#62. The first
                # 10 slots show nine redacted locks; expand reveals the other
                # two authorized picks without exposing any restricted row.
                # LEGEND retains a genuinely full 62-row server offer.
                page.evaluate('''() => {
                  const app=accessTest, state=app.state;
                  const makeRow=(i)=>({
                    event_id:'tier-regression-'+i,
                    scheduled_at:new Date(Date.now()+3600000).toISOString(),
                    surface:'hard',tournament:'Tier Regression',
                    winner_id:'11',betting:{odds:1.80},
                    player1:{id:'11',name:'Alpha',probability:.75},
                    player2:{id:'22',name:'Beta',probability:.25},
                  });
                  const rows=Array.from({length:62},(_,i)=>makeRow(i));
                  const allowed=[rows[5],rows[12],rows[61]];
                  const slots=Array(62).fill('blurred');
                  [5,12,61].forEach(i=>slots[i]='active');
                  const ent={
                    enabled:true,display_state:'active',selection_mode:'curated',
                    visible_picks:3,returned:3,total:62,locked_count:59,
                    see_all:true,blur_remaining:true,slot_states:slots,
                  };
                  const setOffer=(plan,offer,sectionEnt)=> {
                    state.feed={
                      account:{status:'active',plan},
                      daily_picks:offer,prime_picks:offer,value_picks:offer,
                      entitlements:{plan,sections:{
                        daily:sectionEnt,prime:sectionEnt,value:sectionEnt,
                      }},
                    };
                    state.dashboardSearch='';
                    state.dailyHubTournament='';
                    state.dailyHubExpanded=false;
                  };
                  state.ui=state.ui||state.uiSource;
                  setOffer('elite',allowed,ent);
                  for(const tab of ['daily','prime','value']){
                    state.dailyHubTab=tab;
                    app.renderDailyHub();
                    const count=document.querySelector(
                      '#dailyHubTabs [data-daily-hub-tab="'+tab+'"] b'
                    );
                    // #2019: badge = unlocked rows actually rendered (collapsed preview shows 1).
                    if(!count||count.textContent.trim()!=='1')
                      throw new Error(tab+': ELITE collapsed badge must equal rendered unlocked rows');
                    const expectedLabel={daily:'TOP',prime:'LOCKS',value:'VALUE'}[tab];
                    const button=document.querySelector('#dailyHubTabs [data-daily-hub-tab="'+tab+'"]');
                    if(count.getAttribute('aria-hidden')!=='true'||button.getAttribute('aria-label')!==expectedLabel+', 1 predikcia')throw new Error(tab+': wrong collapsed accessible count');
                    const visible=[...document.querySelectorAll('#dailyHubBody tr[data-hub-event]')];
                    const locks=[...document.querySelectorAll('#dailyHubBody tr.hub-row-locked')];
                    if(visible.length!==1||visible[0].dataset.hubEvent!=='tier-regression-5')
                      throw new Error(tab+': first-ten preview must retain only the authorized #6 pick');
                    if(visible[0].querySelector('.hub-rank')?.textContent.trim()!=='6')
                      throw new Error(tab+': ELITE preview compacted original #6 slot');
                    if(locks.length!==9||document.querySelector('#dailyHubExpand')?.hidden)
                      throw new Error(tab+': ELITE preview requires nine redacted locks and expand');
                    if(locks.some(row=>row.hasAttribute('data-hub-event')))
                      throw new Error(tab+': locked placeholder leaked a match ID');
                    state.dailyHubExpanded=true;
                    app.renderDailyHub();
                    const allVisible=[...document.querySelectorAll('#dailyHubBody tr[data-hub-event]')];
                    const allLocks=[...document.querySelectorAll('#dailyHubBody tr.hub-row-locked')];
                    if(allVisible.length!==3||allLocks.length!==59)
                      throw new Error(tab+': expanded ELITE must render three picks and 59 locks');
                    if(document.querySelector('#dailyHubTabs [data-daily-hub-tab="'+tab+'"] b')?.textContent.trim()!=='3')
                      throw new Error(tab+': expanded ELITE badge must equal three rendered picks');
                    const expandedTab=document.querySelector('#dailyHubTabs [data-daily-hub-tab="'+tab+'"]');
                    if(expandedTab.getAttribute('aria-label')!==expectedLabel+', 3 predikcie'||expandedTab.querySelector('b').getAttribute('aria-hidden')!=='true')throw new Error(tab+': wrong expanded accessible count');
                    const expected=new Map([[5,'6'],[12,'13'],[61,'62']]);
                    for(const tr of allVisible){
                      const id=Number(String(tr.dataset.hubEvent||'').split('-').at(-1));
                      const rank=tr.querySelector('.hub-rank')?.textContent.trim();
                      if(expected.get(id)!==rank)
                        throw new Error(tab+': original order mismatch for ELITE '+id+'/'+rank);
                      expected.delete(id);
                    }
                    if(expected.size)throw new Error(tab+': some authorized ELITE rows were hidden');
                    state.dailyHubExpanded=false;
                  }
                  setOffer('legend',rows,{
                    ...ent,visible_picks:62,returned:62,locked_count:0,
                    slot_states:Array(62).fill('active')
                  });
                  state.dailyHubTab='daily';
                  app.renderDailyHub();
                  const count=document.querySelector(
                    '#dailyHubTabs [data-daily-hub-tab="daily"] b'
                  );
                  // #2019: collapsed badge counts the ten rendered rows, not the 62 total.
                  if(!count||count.textContent.trim()!=='10')
                    throw new Error('LEGEND collapsed badge must equal ten rendered rows');
                  if(document.querySelectorAll('#dailyHubBody tr[data-hub-event]').length!==10)
                    throw new Error('LEGEND must retain ten-card default preview');
                }''')
                assert page.get_by_role('tab', name='TOP, 10 predikcií', exact=True).count() == 1
                page.evaluate('''() => {
                  const {state,renderDailyHub}=accessTest;
                  const tab=()=>document.querySelector('#dailyHubTabs [data-daily-hub-tab="daily"]');
                  const noCount=()=>!tab()?.querySelector('.daily-hub-count')&&!tab()?.hasAttribute('aria-label');
                  state.dashboardSearch='__no_matching_prediction__';
                  renderDailyHub();
                  if(!noCount())throw new Error('Filtered empty category leaked count');
                  state.dashboardSearch='';
                  const ent=state.feed.entitlements.sections.daily;
                  state.feed.entitlements.sections.daily={...ent,enabled:false,display_state:'hidden'};
                  renderDailyHub();
                  if(tab())throw new Error('Disabled/hidden category must not be a count-bearing tab');
                  state.feed.daily_picks=[];
                  state.feed.entitlements.sections.daily={...ent,enabled:true,display_state:'blurred',visible_picks:0,returned:0,
                    locked_count:ent.total,blur_remaining:true,slot_states:Array(ent.total).fill('blurred')};
                  renderDailyHub();
                  if(!tab()?.classList.contains('is-locked')||!noCount())throw new Error('Locked category leaked count');
                }''')
                assert not errors, errors
                context.close()
                print(f'PASS access/odds browser regression at {width}px')
            # #2146: six actual browser locales use the same accessible grammar.
            expected = {
                'sk': ['1 predikcia', '3 predikcie', '10 predikcií', '12 predikcií', '22 predikcií'],
                'cz': ['1 predikce', '3 predikce', '10 predikcí', '12 predikcí', '22 predikcí'],
                'en': ['1 prediction', '3 predictions', '10 predictions', '12 predictions', '22 predictions'],
                'de': ['1 Prognose', '3 Prognosen', '10 Prognosen', '12 Prognosen', '22 Prognosen'],
                'pl': ['1 prognoza', '3 prognozy', '10 prognoz', '12 prognoz', '22 prognozy'],
                'hu': ['1 előrejelzés', '3 előrejelzés', '10 előrejelzés', '12 előrejelzés', '22 előrejelzés'],
            }
            for language, words in expected.items():
                context = browser.new_context(viewport={'width': 390, 'height': 900})
                context.route('**/*', route_request)
                page = context.new_page()
                page.goto(ORIGIN + '/index.html?lang=' + language, wait_until='networkidle')
                page.wait_for_function('window.accessTest')
                assert page.evaluate('(ns)=>ns.map(accessTest.dailyHubPredictionCountLabel)', [1,3,10,12,22]) == words
                context.close()
        finally:
            browser.close()


if __name__ == '__main__':
    main()
