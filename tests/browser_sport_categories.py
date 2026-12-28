"""Offline sport Results renderer and filter interaction regression."""
from pathlib import Path
from urllib.parse import urlsplit
import os
from playwright.sync_api import sync_playwright

root = Path('web').resolve()
fixture = """
  loadTT=loadHB=()=>{};
  state.feed={account:{is_admin:true,plan:'admin'}};
  state.route='results';
  const base={start:'2026-12-27T14:00:00Z',rank:1,players:['Adam Test','Ivan Test'],side:0,price:1.75,score:[3,1],league:'Test A'};
  ttResultsCache={hours:72,day:'2026-12-27',items:[base],winners:[{...base,price:null},{...base,price:null,players:['Alex Test','Ján Test'],score:[2,3]}]};
  const home={...base,players:['Test A','Test B'],score:[30,27]};
  hbResultsCache={hours:72,day:'2026-12-27',cards:{daily:[home],goals:[{...home,line:59.5},{...home,league:'Test B',players:['Test C','Test D'],line:53.5}]}};
  document.body.classList.add('blinq-route');
  document.body.innerHTML='<main class="dashboard-main"><section id="routePanel" class="route-panel"></section></main>';
  window.narrow=sport=>{
    if(sport==='tt'){ttVisibleCards=()=>['winner'];ttResultsCache.winners=[];}
    else{hbVisibleCards=()=>['goals'];hbResultsCache.cards.goals=[];}
    renderRoute();
  };
  window.membershipCheck=()=>{
    const opts={membership:'rookie',window:'today'};
    const rows=sportResultsRows(['daily','winner'],opts,ttPeriod,id=>id==='daily'?'hidden':1);
    return rows.length===2&&rows.every(p=>p.winner);
  };
  window.showSport=sport=>{
    ttResultsOn=sport==='tt';hbResultsOn=!ttResultsOn;
    renderRoute=()=>{
      const host=$('routePanel');
      host.innerHTML=ttResultsOn?renderTTResults():renderHBResults();
      wireTTResults(host);
    };
    renderRoute();
  };
"""


def serve(route):
    parsed = urlsplit(route.request.url)
    path = (root / (parsed.path.lstrip('/') or 'index.html')).resolve()
    if parsed.hostname != 'fixture.test' or not path.is_relative_to(root) or not path.is_file():
        route.abort()
    elif path.name == 'app.js':
        src = path.read_text().replace('  boot();\n})();', fixture + '\n})();')
        route.fulfill(body=src, content_type='application/javascript')
    else:
        route.fulfill(path=path)


with sync_playwright() as pw:
    browser = pw.chromium.launch(executable_path=os.getenv('CHROMIUM_PATH'))
    for width in (360, 390, 1280):
        for sport, other, total in [('tt', 'winner', 2), ('hb', 'goals', 3)]:
            p = browser.new_page(viewport={'width': width, 'height': 850})
            p.on('pageerror', lambda e: print(e))
            p.route('**/*', serve)
            p.goto('https://fixture.test/?lang=sk')
            p.evaluate('sport=>showSport(sport)', sport)
            toggle = p.locator('[data-tt-filter-toggle]')
            if toggle.is_visible():
                toggle.click(timeout=2000)
            select = p.locator('#'+sport+'Category')
            rows = p.locator('[data-'+sport+'-result]')
            print(width, sport, select.input_value(), rows.count(), flush=True)
            shots = os.getenv('BLINQ_SCREENSHOTS')
            if shots:
                p.screenshot(path=f'{shots}/{sport}-{width}.png')
            assert select.input_value() == 'all' and rows.count() == total
            assert 'Všetky kategórie' in select.inner_text()
            for value, count in [('daily', 1), (other, 2), ('all', total)]:
                select.select_option(value,timeout=2000)
                assert rows.count() == count
            if sport == 'hb':
                p.locator('#hbLeague').select_option('Test B')
                assert rows.count() == 1
            else:
                assert p.evaluate('membershipCheck()')
                assert '75.0%' in p.locator('body').inner_text()
            p.evaluate('sport=>narrow(sport)', sport)
            assert rows.count() == 0 and select.locator('option').count() == 2
            assert select.input_value() == 'all'
            p.close()
    browser.close()
