"""#2019 part 2: Telegram plane centred in its tile; match-status label sized like ATP/round/surface."""
import os
from urllib.parse import urlparse

from playwright.sync_api import sync_playwright
from browser_runtime_r43 import WEB, ORIGIN, static_route, browser_path

SHOTS = os.getenv('BLINQ_SCREENSHOTS')


def route_request(route):
    if urlparse(route.request.url).path == '/app.js':
        source = (WEB / 'app.js').read_text(encoding='utf-8')
        marker = '  boot();'
        assert source.count(marker) == 1
        route.fulfill(content_type='application/javascript', body=source.replace(
            marker, '  window.part2Test = {state, renderDailyHub, renderTelegramGroupsPanel};\n' + marker))
    else:
        static_route(route)


TELEGRAM = '''() => {
  const app=part2Test,s=app.state;
  s.feed={...(s.feed||{}),account:{status:'active',plan:'pro'}};
  s.ui={...(s.ui||{}),telegram_groups:{enabled:true,groups:[
    {title:'BlinQ Free',description:'Denné predikcie',url:'https://t.me/example_free',min_plan:'rookie'},
    {title:'BlinQ Elite',description:'Uzavretá skupina',url:'https://t.me/example_elite',min_plan:'elite'}]}};
  app.renderTelegramGroupsPanel();
  const host=document.getElementById('telegramGroupsPanel');host.hidden=false;
  host.closest('[hidden]')?.removeAttribute('hidden');
  const out=[...host.querySelectorAll('.tg-group-card')].map(card=>{
    const tile=card.querySelector('.tg-group-icon').getBoundingClientRect();
    const art=card.querySelector('.tg-group-icon path').getBoundingClientRect();
    const st=getComputedStyle(card.querySelector('.tg-group-icon'));
    return {dx:(art.left+art.width/2)-(tile.left+tile.width/2),dy:(art.top+art.height/2)-(tile.top+tile.height/2),
      bg:st.backgroundImage,filter:getComputedStyle(card.querySelector('.tg-group-icon svg')).filter,
      anim:st.animationName,links:[...card.querySelectorAll('a[href]')].map(a=>a.href),
      text:card.querySelector('.tg-group-copy').textContent,locked:card.classList.contains('is-locked')};
  });
  return out;
}'''

STATUS = '''() => {
  const app=part2Test,s=app.state;
  const at=h=>new Date(Date.now()+h*3600000).toISOString();
  const row=(i,h,started)=>({event_id:'s-'+i,scheduled_at:at(h),surface:'hard',tour:'atp',round:'R32',
    tournament:'Status Test',winner_id:'11',betting:{odds:1.8},runtime_match_started:started,
    player1:{id:'11',name:'Alpha '+i,probability:.7},player2:{id:'22',name:'Beta '+i,probability:.3}});
  const rows=[row(0,-1,true),row(1,-1,false),row(2,3,false)];
  const ent={enabled:true,display_state:'active',selection_mode:'curated',visible_picks:3,returned:3,total:3,
    locked_count:0,see_all:true,blur_remaining:false,slot_states:Array(3).fill('active')};
  s.previewPlan=null;
  s.feed={account:{status:'active',plan:'elite'},daily_picks:rows,prime_picks:rows,value_picks:rows,
    entitlements:{plan:'elite',sections:{daily:ent,prime:ent,value:ent}}};
  s.ui=s.ui||s.uiSource;s.dashboardSearch='';s.dailyHubTournament='';s.dailyHubExpanded=false;s.dailyHubTab='daily';
  app.renderDailyHub();
  const meta=id=>document.querySelector('#dailyHubBody tr[data-hub-event="'+id+'"] .hub-tournament-copy small');
  const info=id=>{const m=meta(id);if(!m)return null;const label=m.querySelector('.hub-mobile-started');
    const ref=m.querySelector(':scope > span:not(.hub-mobile-started)');
    const box=n=>{if(!n)return null;const r=n.getBoundingClientRect(),c=getComputedStyle(n);
      return {h:r.height,top:r.top,fs:c.fontSize,lh:c.lineHeight,display:c.display,color:c.color,text:n.textContent};};
    return {label:box(label),ref:box(ref),cls:label?.className||''};};
  return {started:info('s-0'),uncertain:info('s-1'),future:info('s-2'),
    overflow:document.documentElement.scrollWidth>innerWidth+1};
}'''


def main():
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True, executable_path=os.getenv('BLINQ_BROWSER') or browser_path())
        try:
            for width in (320, 390, 1440):
                context = browser.new_context(viewport={'width': width, 'height': 900})
                context.route('**/*', route_request)
                page = context.new_page()
                errors = []
                page.on('pageerror', lambda e: errors.append(str(e)))
                page.goto(ORIGIN + '/index.html?lang=sk', wait_until='networkidle')
                page.wait_for_function('window.part2Test && part2Test.state.ui && document.querySelector("#dailyHubHead")')
                page.evaluate('''() => {document.querySelectorAll('dialog[open]').forEach(d=>d.close());
                  document.querySelector('#bootSplash')?.remove();document.querySelector('#cookieConsent')?.remove();
                  document.querySelector('#appShell').hidden=false;part2Test.state.route='predictions';}''')
                cards = page.evaluate(TELEGRAM)
                assert len(cards) == 2, cards
                for card in cards:
                    assert abs(card['dx']) <= 0.2 and abs(card['dy']) <= 0.2, card
                    assert 'linear-gradient' in card['bg'], card
                    assert card['filter'] == 'none' and card['anim'] == 'none', card
                assert cards[0]['links'] == ['https://t.me/example_free'], cards[0]
                assert cards[1]['locked'] and 'BlinQ Elite' in cards[1]['text'], cards[1]
                if SHOTS:
                    os.makedirs(SHOTS, exist_ok=True)
                    page.locator('#telegramGroupsPanel').screenshot(path=f'{SHOTS}/telegram-{width}.png')
                result = page.evaluate(STATUS)
                assert not result['overflow'], result
                started, uncertain, future = result['started'], result['uncertain'], result['future']
                # Same state logic as before: verified start -> ZAČATÉ, past time unverified -> OVERUJE SA.
                assert 'is-started' in started['cls'] and 'is-uncertain' in uncertain['cls'], result
                assert future['label'] is None, result
                if width <= 600:
                    for item in (started, uncertain):
                        label, ref = item['label'], item['ref']
                        assert label['display'] != 'none', item
                        assert label['fs'] == ref['fs'] and label['lh'] == ref['lh'], item
                        assert abs(label['h'] - ref['h']) <= 1, item
                        # Same row as the chips, or a clean wrap onto the next chip row.
                        assert abs(label['top'] - ref['top']) <= 1 or label['top'] >= ref['top'] + ref['h'], item
                    assert started['label']['text'] == 'ZAČATÉ' and uncertain['label']['text'] == 'OVERUJE SA', result
                    if SHOTS:
                        page.locator('#dailyHub').screenshot(path=f'{SHOTS}/status-label-{width}.png')
                assert not errors, errors
                context.close()
                print(f'PASS #2019 telegram tile + status label {width}px')
        finally:
            browser.close()


if __name__ == '__main__':
    main()
