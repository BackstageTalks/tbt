"""Whole offer, MODEL column: percentage and projection never overlap or get clipped on desktop."""
from urllib.parse import urlparse
from playwright.sync_api import sync_playwright
from browser_runtime_r43 import ORIGIN, WEB, browser_path, static_route
def rr(route):
    if urlparse(route.request.url).path!="/app.js": return static_route(route)
    s=(WEB/"app.js").read_text(); route.fulfill(content_type="application/javascript",body=s.replace("  boot();","  window.H={state,dailyHubRow,dailyHubColumns,dailyHubColumnKeys,ttLeagueVisual};\n  boot();"))
with sync_playwright() as pw:
    b=pw.chromium.launch(executable_path=browser_path())
    for w in (1024,1345,1600):
        p=b.new_page(viewport=dict(width=w,height=900),device_scale_factor=2); p.route("**/*",rr); p.goto(ORIGIN+"/index.html?lang=sk",wait_until="networkidle"); p.wait_for_function("window.H&&H.state.ui")
        for tab in ('see_all',):
            p.evaluate("""tab=>{document.querySelector('#bootSplash')?.remove();document.querySelector('#cookieConsent')?.remove();document.querySelector('#authDialog')?.close();
            for(const [q,v] of [['#appShell',false],['#predictionsView',false],['#routePanel',true]])document.querySelector(q).hidden=v;H.state.route='predictions';
            const base={event_id:'x',scheduled_at:'2027-01-03T16:00:00Z',tour:'ATP',tournament:'United Cup, Singles',surface:'hard',player1:{id:'A',name:'Hubert Hurkacz'},player2:{id:'B',name:'Jerome Kym'},selection_id:'A',pick:'Hubert Hurkacz',selection:'Hubert Hurkacz',projection_confidence:.67,data_depth:.9};
            const A={...base,market:'aces',source_tab:'ace',projection:10.88,projection_model:'ace-count-projection-v4',projection_scope:'player',market_line:9.5,ou_side:'over',price_contract:'player_total_ou',price_status:'priced_projection',odds:1.62},G={...base,market:'games',projection:20.4,market_line:18.5,ou_side:'over',odds:1.63},W={...base,odds:1.29,probability:.86,blinq_probability:.86,model_probability:.86};
const L=H.dailyHubColumns(tab),K=H.dailyHubColumnKeys(tab);document.querySelector('#dailyHub').dataset.tab=tab;
            document.querySelector('#dailyHubHead').innerHTML='<tr>'+L.map((v,i)=>'<th class=hub-head-'+K[i]+'>'+v+'</th>').join('')+'</tr>';
            const a=document.querySelector('#dailyHubBody');a.innerHTML=[[W,'prime'],[G,'games'],[A,'ace']].map(([r,t],i)=>H.dailyHubRow({...r,_hub_source:t},'see_all',false,i)).join('');
[...a.children].forEach(r=>[...r.children].forEach((c,i)=>c.dataset.label=L[i]||''));
}""",tab)
            p.wait_for_timeout(200)
            boxes=p.evaluate("""()=>[...document.querySelectorAll('.hub-seeall-model')].map(m=>{
              const r=q=>{const b=m.querySelector(q).getBoundingClientRect();return [b.left,b.top,b.right,b.bottom]};
              const c=m.closest('td').getBoundingClientRect();
              return {pct:r('.hub-seeall-confidence'),num:r('.hub-number-stack strong'),label:r('.hub-number-stack small'),right:c.right};})""")
            assert len(boxes)==2,(w,boxes)
            for x in boxes:
                assert x['pct'][3]<=min(x['num'][1],x['label'][1])+1,(w,x)
                assert max(x['pct'][2],x['num'][2],x['label'][2])<=x['right']+1,(w,x)
    b.close()
print("PASS")
