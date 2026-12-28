"""Offline Chromium proof for opt-in tennis projection labels (D2)."""
import os
from pathlib import Path
from urllib.parse import urlparse
from playwright.sync_api import sync_playwright
from browser_runtime_r43 import ORIGIN, WEB, browser_path, static_route

def route_request(route):
    if urlparse(route.request.url).path != "/app.js":
        return static_route(route)
    source = (WEB / "app.js").read_text()
    assert source.count("  boot();") == 1
    route.fulfill(content_type="application/javascript",body=source.replace("  boot();",
        "  window.d2Harness={state, dailyHubRow, marketPreviewCard, aceProjectionDetailHtml, tennisProjectionCardLabels,dailyHubColumns,dailyHubColumnKeys};\n  boot();"))

def main():
    out = Path(os.getenv("BLINQ_SCREENSHOTS", "/tmp/blinq-track-D/d2-evidence"))
    out.mkdir(parents=True,exist_ok=True)
    with sync_playwright() as pw:
        browser=pw.chromium.launch(headless=True, executable_path=browser_path())
        for width in (360,390,1280):
            ctx=browser.new_context(viewport={"width":width,"height":920})
            ctx.route("**/*",route_request)
            page=ctx.new_page()
            page.goto(ORIGIN+"/index.html?lang=sk",wait_until="networkidle")
            page.wait_for_function("window.d2Harness && d2Harness.state.ui")
            page.evaluate("""() => {
              const t=d2Harness;
              document.querySelector('#bootSplash')?.remove();
              document.querySelector('#cookieConsent')?.remove();
              const base={event_id:'synthetic-local-ace-ui',scheduled_at:'2027-01-03T16:00:00Z',tour:'ATP',tournament:'Synthetic fixture',surface:'clay',
                player1:{id:'A',name:'Synthetic Alpha'},player2:{id:'B',name:'Synthetic Beta'},selection_id:'A',pick:'Synthetic Alpha',selection:'Synthetic Alpha',
                projection_model:'ace-count-projection-v4',projection:8.1,opponent_projection:3.4,projection_confidence:.78,projection_scope:'player',projection_samples:{player1:25,player2:30},data_depth:.95};
              const own={...base,market:'aces',price_status:'projection_only',price_contract:'player_total_ou',market_line:6.5,ou_side:'over',
                local_ou_line_basis:'model_projection_min_gt_1_ace_v2',odds:null,projection_metric:'aces'};
              const most={...base,market:'most_aces',price_contract:'player_superiority',price_status:'priced_projection',odds:1.59,odds_source:'blinq_statistical',
                price_basis:'blinq_user_most_aces_confidence_band_v1',odds_contract_version:'most_aces_local_statistical_v1'};
              const three={...most,odds_source:'pulse_sk',provider_id:5,odds_bookmaker:'Niké',odds_contract_version:'most_aces_pulse_3way_v1',odds:1.9};
              const other={...base,market:'match_winner',odds:1.7};
              t.fixtures={own,most,three,other};
              t.state.ui.presentation_flags={};
              document.querySelector('#authDialog')?.close();
              document.querySelector('#appShell').hidden=false;
              document.querySelector('#predictionsView').hidden=false;
              document.querySelector('#routePanel').hidden=true;
              t.state.route='predictions';t.state.previewPlan=null;
              const area=document.querySelector('#dailyHubBody');
              const labels=t.dailyHubColumns('ace_winner'),keys=t.dailyHubColumnKeys('ace_winner');document.querySelector('#dailyHub').dataset.tab='ace_winner';
              document.querySelector('#dailyHubHead').innerHTML='<tr>'+labels.map((v,i)=>'<th class=hub-head-'+keys[i]+'>'+v+'</th>').join('')+'</tr>';
              t.render=()=>{
                area.innerHTML=t.dailyHubRow(own,'ace',false,0)+t.dailyHubRow(most,'ace_winner',false,1)+t.dailyHubRow(three,'ace_winner',false,2);
                area.querySelectorAll('tr').forEach(row=>[...row.children].forEach((cell,i)=>cell.dataset.label=labels[i]||''));
              };
              const frozen=JSON.stringify(t.fixtures);t.render();
              if(area.querySelector('.tennis-projection-label'))throw Error('off not identical');
              if(t.tennisProjectionCardLabels(other)!=='')throw Error('other market changed');
              t.frozen=frozen;
            }""")
            page.locator(".daily-hub-table").screenshot(path=str(out/f"d2-{width}-before.png"))
            page.evaluate("""() => {
               const t=d2Harness;t.state.ui.presentation_flags.tennis_projection_labels_v1=true;t.render();
               const own=t.tennisProjectionCardLabels(t.fixtures.own),most=t.tennisProjectionCardLabels(t.fixtures.most),
               three=t.tennisProjectionCardLabels(t.fixtures.three);
               if(!own.includes('Štatistická predikcia, nie kurz stávkovej'))throw Error('local O/U label missing');
               if(!most.includes('Remíza neprehráva')||!most.includes('Štatistická predikcia'))throw Error('local Most Aces label missing');
               if(!three.includes('Remíza prehráva')||three.includes('Remíza neprehráva')||three.includes('Štatistická predikcia'))throw Error('three-way wrongly labelled');
               if(t.tennisProjectionCardLabels(t.fixtures.other)!=='')throw Error('other market changed');
               if(JSON.stringify(t.fixtures)!==t.frozen)throw Error('source mutation');
               if(document.querySelectorAll('#dailyHubBody .tennis-projection-label').length!==4)throw Error('unexpected visible label count');
               if(document.documentElement.scrollWidth>innerWidth+1)throw Error('overflow');
            }""")
            page.locator(".daily-hub-table").screenshot(path=str(out/f"d2-{width}-after.png"))
            print(f"PASS flag off/on, market contract, source immutability and layout: {width}px")
            ctx.close()
        browser.close()

if __name__=="__main__":
    main()
