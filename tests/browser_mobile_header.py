"""Offline real-renderer checks for mobile header, joined groups and prediction cards."""
import os
import json
from pathlib import Path
from urllib.parse import urlparse
from playwright.sync_api import sync_playwright
from browser_runtime_r43 import WEB, ORIGIN, static_route, browser_path

def route_request(route):
    if urlparse(route.request.url).path == '/app.js':
        source=(WEB/'app.js').read_text(encoding='utf-8')
        source=source.replace('  boot();','  window.mobileTest={state,dailyHubRow,renderProjectGroupBar,renderInsightBell,applyManagedPageBackground,applyPanel,panelRevealActive,panelUpdateEdges};\n  boot();')
        route.fulfill(content_type='application/javascript',body=source)
    else:
        static_route(route)

def check_scrolling_header(page,width):
    page.evaluate("document.querySelector('#authDialog')?.close()")
    fixed=page.evaluate("""()=>{
      const rail=document.querySelector('#headerIconRail'),logo=document.querySelector('.header-top>.brand'),profile=document.querySelector('#profileButton');
      const a=logo.getBoundingClientRect(),b=rail.getBoundingClientRect(),c=profile.getBoundingClientRect();
      return {fixed:a.left>=-1&&c.right<=innerWidth+1&&a.right<=b.left+1&&b.right<=c.left+1,
              overflow:document.documentElement.scrollWidth-innerWidth,railWidth:b.width};
    }""")
    assert page.locator('#profileButton').bounding_box()['height']>=(44 if width<=900 else 36),width
    assert fixed['fixed'] and fixed['overflow']<=2 and fixed['railWidth']>=44,(width,fixed)
    # Native TT/HB representation: no old crowded-header suppression and no
    # duplicate notification buttons in the visible rail.
    assert page.locator('#ttNavLink').is_visible(),width
    assert page.locator('#ttNotifyButton').is_hidden(),width
    assert page.locator('#hbNotifyButton').is_hidden(),width
    controls=page.locator('#headerIconRail > :is(a.nav-icon-link,button.nav-action-icon,#bqm-projects):visible')
    for i in range(controls.count()):
        n=controls.nth(i); n.evaluate("n=>n.scrollIntoView({block:'nearest',inline:'center',behavior:'instant'})"); page.wait_for_timeout(40)
        hit=n.evaluate("""node=>{
          const box=node.getBoundingClientRect(),r=document.querySelector('#headerIconRail').getBoundingClientRect();
          const hit=document.elementFromPoint(box.x+box.width/2,box.y+box.height/2);
          return box.width>=44&&box.height>=44&&box.left>=r.left-1&&box.right<=r.right+1&&!!hit&&node.contains(hit);
        }""")
        assert hit,(width,'rail control inaccessible',i)
    if width<=900:
        # Unnamed capacity probes only; no extra production route/handler.
        page.evaluate("""()=>{
          const rail=document.querySelector('#headerIconRail');for(let i=0;i<16;i++){const btn=document.createElement('button');btn.className='nav-action-icon';btn.dataset.syntheticCapacity='1';btn.textContent=String(i+1);rail.append(btn);}
          rail.scrollLeft=0;mobileTest.panelUpdateEdges();
        }""")
        assert page.evaluate("document.querySelector('#headerIconRail').scrollWidth>document.querySelector('#headerIconRail').clientWidth"),width
        frame=page.locator('.header-icon-frame')
        assert frame.get_attribute('data-more-after')=='1',width
        assert frame.get_attribute('data-more-before')=='0',width
        def fixed_positions():
            return page.evaluate("""()=>['.header-top>.brand','#profileButton'].map(sel=>{
                const r=document.querySelector(sel).getBoundingClientRect();return [Math.round(r.left),Math.round(r.right),Math.round(r.top)]})""")
        start_fixed=fixed_positions()
        # Real mouse-wheel over the rail (fine pointer) and keyboard focus.
        rail=page.locator('#headerIconRail')
        if page.evaluate("matchMedia('(pointer: fine)').matches"):
            rect=rail.bounding_box();page.mouse.move(rect['x']+rect['width']/2,rect['y']+rect['height']/2);page.mouse.wheel(0,120)
            page.wait_for_function("document.querySelector('#headerIconRail').scrollLeft>0")
        rail.focus();page.keyboard.press('End')
        page.wait_for_function("(()=>{const r=document.querySelector('#headerIconRail');return r.scrollLeft>=r.scrollWidth-r.clientWidth-1})()")
        page.evaluate('mobileTest.panelUpdateEdges()')
        assert frame.get_attribute('data-more-before')=='1' and frame.get_attribute('data-more-after')=='0',width
        assert fixed_positions()==start_fixed,(width,'logo/profile moved while rail scrolled')
        last=page.locator('[data-synthetic-capacity]').last
        assert last.evaluate("""node=>{const r=node.getBoundingClientRect(),hit=document.elementFromPoint(r.x+r.width/2,r.y+r.height/2);return !!hit&&node.contains(hit)}"""),width
        page.keyboard.press('Home');page.wait_for_function("document.querySelector('#headerIconRail').scrollLeft<=1")
        # A visible existing active route can be revealed without moving the
        # whole page, and reduced-motion must use the immediate path.
        page.emulate_media(reduced_motion='reduce')
        active=page.evaluate("""()=>{
          const rail=document.querySelector('#headerIconRail');
          const links=[...rail.querySelectorAll('a.nav-icon-link')].filter(n=>n.getClientRects().length);
          const active=links.at(-1),old=links.map(n=>[n,n.classList.contains('active'),n.getAttribute('aria-current')]);
          links.forEach(n=>{n.classList.remove('active');n.removeAttribute('aria-current')});
          active.classList.add('active');active.setAttribute('aria-current','page');
          const y=scrollY;mobileTest.panelRevealActive();
          const r=active.getBoundingClientRect(),rr=rail.getBoundingClientRect();
          old.forEach(([n,cls,aria])=>{n.classList.toggle('active',cls);if(aria===null)n.removeAttribute('aria-current');else n.setAttribute('aria-current',aria)});
          return r.left>=rr.left-1&&r.right<=rr.right+1&&scrollY===y;
        }""")
        assert active,(width,'active route not revealed under reduced motion')
        again=page.evaluate("""()=>{
          const rail=document.querySelector('#headerIconRail'),links=[...rail.querySelectorAll('a.nav-icon-link')].filter(n=>n.getClientRects().length),last=links.at(-1);
          const old=links.map(n=>[n,n.classList.contains('active'),n.getAttribute('aria-current')]);
          const light=on=>{links.forEach(n=>{n.classList.remove('active');n.removeAttribute('aria-current')});last.classList.toggle('active',on);rail.scrollLeft=0;mobileTest.panelRevealActive();return rail.scrollLeft;};
          light(false);const first=light(true),repaint=light(true);light(false);const back=light(true);
          old.forEach(([n,cls,aria])=>{n.classList.toggle('active',cls);if(aria!==null)n.setAttribute('aria-current',aria)});
          return {first,repaint,back};
        }""")
        assert again['repaint']==0 and again['back']==again['first'] and (width>390 or again['first']>0),(width,'reveal once per page change',again)
        page.emulate_media(reduced_motion='no-preference')
        page.evaluate("document.querySelectorAll('[data-synthetic-capacity]').forEach(n=>n.remove());document.querySelector('#headerIconRail').scrollLeft=0;mobileTest.panelUpdateEdges()")
    if os.getenv('BLINQ_SCREENSHOTS') and width in (320,360,390,768,1348,1440):
        out=Path(os.environ['BLINQ_SCREENSHOTS'])/'header-scroll';out.mkdir(parents=True,exist_ok=True)
        page.locator('.header-top').screenshot(path=str(out/f'after-{width}.png'))

def main():
    with sync_playwright() as pw:
        browser=pw.chromium.launch(headless=True,executable_path=os.getenv('BLINQ_BROWSER') or browser_path())
        try:
            for width in (320,360,390,430,500,520,600,768,900,1348,1440):
                page=browser.new_page(viewport={'width':width,'height':850})
                errors=[]
                page.on('pageerror',lambda e:errors.append(str(e)))
                page.route('**/*',route_request)
                # Real browser paint observations from the synthetic navigation,
                # before any simulated user interaction. Diagnostic only: this
                # fixture force-opens the app shell and does not model network
                # throttling or authenticated production Lighthouse performance.
                page.add_init_script("""() => {
                    let latest = null;
                    if (PerformanceObserver.supportedEntryTypes.includes('largest-contentful-paint')) {
                        const observer = new PerformanceObserver(list => {
                            for (const entry of list.getEntries()) latest = entry.startTime;
                        });
                        observer.observe({type:'largest-contentful-paint',buffered:true});
                        window.__headerLcpDiagnostic = () => {
                            for (const entry of observer.takeRecords()) latest = entry.startTime;
                            return Number.isFinite(latest) ? Math.round(latest) : null;
                        };
                    }
                }""")
                page.goto(ORIGIN+'/index.html?lang=sk',wait_until='networkidle')
                page.wait_for_function('window.mobileTest && mobileTest.state.ui')
                page.evaluate('''() => {
                    document.querySelector('#bootSplash')?.remove();
                    document.querySelector('#cookieConsent')?.remove();
                    document.querySelectorAll('dialog[open]').forEach(d=>d.close());
                    document.getElementById('appShell').hidden=false;
                    const h=mobileTest;h.state.feed.account={id:'synthetic-header',plan:'rookie',status:'active',project_groups:[{id:'one',name:'Platba PO',joined:true,active:true}]};
                    h.state.insights=[
                      {id:'project-one',read:false,type:'info',audience_mode:'groups',group_ids:['one']},
                      {id:'info-one',read:false,type:'info',audience_mode:'levels'}
                    ];
                    h.state.ui.notifications={enabled:true,live_min_level:'elite'};h.renderInsightBell();h.renderProjectGroupBar();h.applyPanel();
                    const row={event_id:'test',scheduled_at:new Date(Date.now()+3600000).toISOString(),tour:'ATP',tournament:'Beijing, China',surface:'hard',player1:{id:'one',name:'Andrey Rublev',rank:26},player2:{id:'two',name:'Roman Safiullin',rank:102},pick:'Andrey Rublev',model_probability:.703,odds:1.67};
                    document.getElementById('dailyHubBody').innerHTML=h.dailyHubRow(row,'daily',false,0);
                    document.getElementById('dailyHub').dataset.tab='daily';
                    document.getElementById('dailyHubEmpty').hidden=true;
                    window.groupCalls=[];
                    document.getElementById('projectGroupBar').onclick=e=>{const b=e.target.closest('[data-project-group-open]');if(b)groupCalls.push(b.dataset.projectGroupOpen);};
                }''')
                page.wait_for_timeout(200)
                if width in (320,390,768,1440) and os.getenv('BLINQ_SCREENSHOTS'):
                    lcp=page.evaluate("window.__headerLcpDiagnostic?.() ?? null")
                    out=Path(os.environ['BLINQ_SCREENSHOTS'])/'header-scroll'
                    out.mkdir(parents=True,exist_ok=True)
                    (out/f'paint-diagnostic-{width}.json').write_text(json.dumps({
                        'fixture':'synthetic-header-forced-shell-unthrottled',
                        'viewport_width':width,'viewport_height':850,
                        'observed_lcp_ms':lcp,
                        'acceptance_measurement':False,
                    })+'\n',encoding='utf-8')
                check_scrolling_header(page,width)
                if width <= 900:
                    # #2675: the original route links become reachable in the
                    # scrolling header; bottom route/menu controls stay intact.
                    page.wait_for_function("document.body.classList.contains('bqm-enabled')")
                    assert page.locator('#headerIconRail .nav-icon-link:visible').count() >= 4, width
                    assert page.locator('.mobile-icon-nav').is_hidden(), width
                    assert page.locator('#bqm-toggle').is_hidden(), width
                    assert page.locator('.header-top > .brand img.brand-source-logo').get_attribute('src') == '/assets/blinq_logo.svg'
                    assert page.locator('#mobileTabs').is_visible(), width
                    labels = page.locator('#mobileTabs').inner_text()
                    assert all(label in labels for label in ('Tenis', 'Výsledky', 'Viac')), (width, labels)
                    assert page.locator('#mobileTabs #bqm-more').is_visible(), width
                    for control in ('#insightShortcut', '#topUpgradeButton', '#insightBell', '#profileButton'):
                        node = page.locator(control)
                        if node.is_visible():
                            node.scroll_into_view_if_needed()
                            box = node.bounding_box()
                            assert box and box['width'] >= 44 and box['height'] >= 44, (width, control, box)
                            assert 0 <= box['x'] and box['x']+box['width'] <= width+1, (width, control, box)
                    assert page.evaluate('document.documentElement.scrollWidth <= innerWidth + 2'), width
                    if width <= 600:
                        # A published mobile field changes only the phone court
                        # layer; missing or unsafe values retain its original art.
                        backgrounds = page.evaluate("""() => {
                          const h=mobileTest, hero=h.state.ui.elements.HERO_BANNER_1.content;
                          const old=hero.site_mobile_background_url;
                          const before=getComputedStyle(document.body,'::before').backgroundImage;
                          hero.site_mobile_background_url='/assets/blinq_page_background.webp';
                          h.applyManagedPageBackground();
                          const custom=getComputedStyle(document.body,'::before').backgroundImage;
                          hero.site_mobile_background_url='javascript:alert(1)';
                          h.applyManagedPageBackground();
                          const unsafe=getComputedStyle(document.body,'::before').backgroundImage;
                          if(old===undefined)delete hero.site_mobile_background_url;
                          else hero.site_mobile_background_url=old;
                          h.applyManagedPageBackground();
                          return {before,custom,unsafe};
                        }""")
                        assert 'blinq_mobile_court.webp' in backgrounds['before'], (width, backgrounds)
                        assert 'blinq_page_background.webp' in backgrounds['custom'], (width, backgrounds)
                        assert 'blinq_mobile_court.webp' in backgrounds['unsafe'], (width, backgrounds)
                        # Chrome hides its address bar during scrolling. The court's
                        # cover geometry must be tied to a stable viewport, not
                        # inset:0 (which changes its image crop as bars move).
                        court_layer = page.evaluate("""() => {
                          const body = document.body;
                          const start = getComputedStyle(body, '::before');
                          const initialHeight = start.height;
                          const initialImage = start.backgroundImage;
                          window.scrollTo(0, Math.min(400, document.documentElement.scrollHeight - innerHeight));
                          const scrolled = getComputedStyle(body, '::before');
                          const snapshot = {
                            bodyImage: getComputedStyle(body).backgroundImage,
                            bodyAttachment: getComputedStyle(body).backgroundAttachment,
                            position: start.position, top: start.top, bottom: start.bottom,
                            initialHeight, scrolledHeight: scrolled.height,
                            initialImage, scrolledImage: scrolled.backgroundImage,
                            supportsLargeViewport: CSS.supports('height', '100lvh')
                          };
                          window.scrollTo(0, 0);
                          return snapshot;
                        }""")
                        assert court_layer['bodyImage'] == 'none', (width, court_layer)
                        assert court_layer['bodyAttachment'] == 'scroll', (width, court_layer)
                        assert court_layer['position'] == 'fixed', (width, court_layer)
                        assert court_layer['top'] == '0px', (width, court_layer)
                        assert court_layer['supportsLargeViewport'], (width, court_layer)
                        assert abs(float(court_layer['initialHeight'][:-2]) - 850) <= 1, (width, court_layer)
                        assert court_layer['initialHeight'] == court_layer['scrolledHeight'], (width, court_layer)
                        assert court_layer['initialImage'] == court_layer['scrolledImage'], (width, court_layer)

                    if width <= 600:
                        # Screenshot regression: the hero creative must touch its
                        # rounded frame, not sit 10px below a dark top strip.
                        hero_gap = page.evaluate("""() => {
                          const frame=document.querySelector('#dashboardHero');
                          const slide=frame?.querySelector('.hero-slide.is-active');
                          if (!slide) return null;
                          return {margin:getComputedStyle(slide).marginTop,
                            top:slide.getBoundingClientRect().top-frame.getBoundingClientRect().top};
                        }""")
                        assert hero_gap and hero_gap['margin'] == '0px', (width, hero_gap)
                        assert abs(hero_gap['top']) <= 2, (width, hero_gap)

                        # Real ace card renderer: show its unchanged numeric value,
                        # but never repeat the lower 'projekcia' label on mobile.
                        ace_caption = page.evaluate("""() => {
                          const hub=document.getElementById('dailyHub');
                          const body=document.getElementById('dailyHubBody');
                          const oldTab=hub.dataset.tab, oldHtml=body.innerHTML;
                          try {
                            const row={event_id:'ace-mobile-css-test',
                              scheduled_at:new Date(Date.now()+3600000).toISOString(),
                              tour:'ATP',tournament:'Basel, Switzerland',surface:'hard',
                              player1:{id:'p1',name:'Jiri Lehecka'},
                              player2:{id:'p2',name:'Valentin Vacherot'},
                              market:'aces',projection:9.62,
                              selection:'Valentin Vacherot Under 14.5 Aces',
                              projection_confidence:.66,odds:2};
                            body.innerHTML=mobileTest.dailyHubRow(row,'ace',false,0);
                            hub.dataset.tab='ace';
                            const tr=body.querySelector('tr[data-hub-market="ace"]');
                            tr?.classList.remove('hub-row-locked');
                            const cell=tr?.querySelector('td:nth-child(7)');
                            const number=cell?.querySelector('.hub-number-stack strong');
                            const caption=cell?.querySelector('.hub-number-stack small');
                            if(cell && !cell.dataset.label)cell.dataset.label='PROJEKCIA';
                            return {value:number?.textContent?.trim(),caption:caption?.textContent?.trim(),
                              display:caption?getComputedStyle(caption).display:null,
                              gap:cell?getComputedStyle(cell).columnGap:null,
                              labelContent:cell?getComputedStyle(cell,'::before').content:null};
                          } finally {body.innerHTML=oldHtml;hub.dataset.tab=oldTab;}
                        }""")
                        assert ace_caption and ace_caption['value'] == '9.62', (width, ace_caption)
                        assert ace_caption['display'] == 'none', (width, ace_caption)
                        assert ace_caption['gap'] == '12px', (width, ace_caption)
                        assert 'PROJEKCIA' in ace_caption['labelContent'], (width, ace_caption)

                    if width <= 600:
                        # Actual Chromium-computed surfaces, including locked TG cards.
                        surfaces = page.evaluate("""() => {
                          const panel = document.getElementById('telegramGroupsPanel');
                          if (!panel) return null;
                          const open = document.createElement('div');
                          open.className = 'tg-group-card';
                          open.textContent = 'TEST OPEN';
                          const locked = document.createElement('div');
                          locked.className = 'tg-group-card is-locked';
                          locked.textContent = 'TEST LOCKED';
                          panel.append(open, locked);
                          const bg = el => getComputedStyle(el).backgroundColor;
                          const snapshot = {panel:bg(panel), open:bg(open), locked:bg(locked),
                            panelBorder:getComputedStyle(panel).borderRadius,
                            openBorder:getComputedStyle(open).borderRadius};
                          open.remove(); locked.remove();
                          return snapshot;
                        }""")
                        assert surfaces is not None, (width, 'missing Telegram panel')
                        assert surfaces['panel'] == 'rgba(3, 23, 17, 0.35)', (width, surfaces)
                        assert surfaces['open'] == 'rgba(3, 23, 17, 0.6)', (width, surfaces)
                        assert surfaces['locked'] == 'rgba(3, 23, 17, 0.6)', (width, surfaces)
                        assert surfaces['panelBorder'] == '11px' and surfaces['openBorder'] == '11px', (width, surfaces)
                        # Check glyph bounds, not just CSS font-size or card boxes:
                        # KPI values must stay inside dividers even at 320px.
                        kpi_fit = page.evaluate("""() => {
                          const cells = [...document.querySelectorAll('#dashboardKpis .dashboard-kpi')];
                          if (cells.length !== 4) return {count:cells.length, fits:false};
                          const data = ['+19.92u', '+51.78u'];
                          return {count:cells.length, fits:data.every((value, i) => {
                            const el = cells[i].querySelector('strong');
                            if (!el) return false;
                            const previous = el.textContent;
                            el.textContent = value;
                            const range=document.createRange();
                            range.selectNodeContents(el);
                            const text=range.getBoundingClientRect();
                            const bounds=cells[i].getBoundingClientRect();
                            el.textContent=previous;
                            return text.left >= bounds.left+2 &&
                                   text.right <= bounds.right-2 &&
                                   text.width <= bounds.width-4;
                          })};
                        }""")
                        assert kpi_fit['count'] == 4 and kpi_fit['fits'], (width, kpi_fit)

                    live = page.locator('#insightShortcut')
                    assert live.get_attribute('data-upgrade-plan') == 'elite', width
                    assert 'is-access-locked' in (live.get_attribute('class') or ''), width
                    assert page.locator('#insightShortcut .live-access-lock').is_visible(), width
                    if width == 390:
                        # Managed hero h2 children may carry independent font-size!important.
                        # Verify the real computed headline fits within the compact banner.
                        hero_fit = page.evaluate("""() => {
                          const hero=document.querySelector('#dashboardHero');
                          const title=hero?.querySelector('.dashboard-hero-copy h2, .hero-copy h2');
                          if (!hero || !title) return null;
                          const h=hero.getBoundingClientRect(),t=title.getBoundingClientRect();
                          return {heroTop:h.top,heroBottom:h.bottom,titleTop:t.top,titleBottom:t.bottom};
                        }""")
                        assert hero_fit is not None, (width, 'missing banner title')
                        assert hero_fit['titleTop'] >= hero_fit['heroTop']-2, (width, hero_fit)
                        assert hero_fit['titleBottom'] <= hero_fit['heroBottom']+2, (width, hero_fit)
                        premium = page.evaluate("""() => {
                          const css=[...document.querySelectorAll('link[rel="stylesheet"]')].find(n=>n.href.includes('blinq-mobile-visual.css'));
                          const k=document.querySelector('#dashboardKpis .dashboard-kpi');
                          const row=document.querySelector('#dailyHub .daily-hub-table tbody tr:not(.hub-row-locked)');
                          // Authenticated nav selection is mocked in this static fixture;
                          // isolate its visual class without changing route/access behavior.
                          const active=document.querySelector('#mobileTabs .active') || document.querySelector('#mobileTabs a');
                          const wasActive=active?.classList.contains('active');
                          if(active && !wasActive)active.classList.add('active');
                          const navBg=active?getComputedStyle(active).backgroundImage:null;
                          const navLine=active?getComputedStyle(active,'::after').backgroundColor:null;
                          if(active && !wasActive)active.classList.remove('active');
                          const cards=[...document.querySelectorAll('#dashboardKpis .dashboard-kpi')];
                          const pick=row?.querySelector('.hub-pick-stack strong');
                          const odds=row?.querySelector('.hub-odds .hub-number-stack strong');
                          const pbar=row?.querySelector('.hub-confidence>i');
                          const rect=el=>el?el.getBoundingClientRect():null;
                          return {css:css?.href||'',kpiBg:k?getComputedStyle(k).backgroundImage:null,kpiBgColor:k?getComputedStyle(k).backgroundColor:null,
                            kpiAccent:k?getComputedStyle(k,'::before').content:null,
                            kpiRadius:k?getComputedStyle(k).borderRadius:null,
                            kpiValueSize:k?.querySelector('strong')?getComputedStyle(k.querySelector('strong')).fontSize:null,
                            kpiIconSize:k?.querySelector('span svg')?getComputedStyle(k.querySelector('span svg')).width:null,
                            cards:cards.map(n=>({left:rect(n).left,right:rect(n).right,top:rect(n).top,bottom:rect(n).bottom})),
                            pickSize:pick?getComputedStyle(pick).fontSize:null,
                            oddsColor:odds?getComputedStyle(odds).color:null,
                            confidenceBar:pbar?getComputedStyle(pbar).display:null,
                            rowBg:row?getComputedStyle(row).backgroundImage:null,rowBgColor:row?getComputedStyle(row).backgroundColor:null,
                            pickBg:row?.querySelector('.hub-pick')?getComputedStyle(row.querySelector('.hub-pick')).backgroundColor:null,
                            heroRadius:document.querySelector('#dashboardHero')?getComputedStyle(document.querySelector('#dashboardHero')).borderRadius:null,navBg,navLine};
                        }""")
                        assert 'sports-intelligence=20261030-1' in premium['css'], premium
                        assert premium['rowBg'] == 'none' and premium['rowBgColor'] == 'rgba(3, 23, 17, 0.84)', premium
                        assert premium['pickBg'] == 'rgba(0, 0, 0, 0)', premium
                        assert premium['heroRadius'] == '11px', premium
                        assert premium['navBg'] == 'none', premium
                        assert premium['navLine'] == 'rgb(85, 231, 170)', premium
                        assert premium['kpiBg'] == 'none' and premium['kpiBgColor'] == 'rgba(0, 0, 0, 0)', premium
                        assert premium['kpiAccent'] == 'none', premium
                        assert premium['kpiRadius'] == '0px', premium
                        assert 18 <= float(premium['kpiValueSize'].replace('px','')) <= 23, premium
                        assert premium['kpiIconSize'] == '16px', premium
                        assert len(premium['cards']) == 4, premium
                        # Approved compact four-slot strip: all values on one row.
                        k=premium['cards']
                        assert abs(k[0]['top']-k[1]['top'])<=1 and abs(k[2]['top']-k[3]['top'])<=1, premium
                        assert abs(k[2]['top']-k[0]['top'])<=1, premium
                        assert all(0<=c['left']<c['right']<=390+1 for c in premium['cards']), premium
                        assert premium['confidenceBar'] == 'none', premium
                        assert float(premium['pickSize'].replace('px','')) >= 12, premium
                        grid_fit = page.evaluate("""() => {
                          const hub=document.querySelector('#dailyHub'),row=document.querySelector('#dailyHubBody tr:not(.hub-row-locked)');
                          if(!hub || !row)return null;
                          const previous=hub.dataset.tab;hub.dataset.tab='daily';
                          const rect=selector=>{const node=row.querySelector(selector),r=node?.getBoundingClientRect();return r?{left:r.left,right:r.right,top:r.top,bottom:r.bottom}:null};
                          const result={areas:getComputedStyle(row).gridTemplateAreas,
                            pick:rect('.hub-pick'),odds:rect('.hub-odds'),
                            confidence:rect('.hub-confidence-cell'),action:rect('.hub-action-cell')};
                          if(previous === undefined)delete hub.dataset.tab;else hub.dataset.tab=previous;
                          return result;
                        }""")
                        assert grid_fit and all(grid_fit[k] for k in ('pick','odds','confidence','action')),grid_fit
                        # Premium compact card: players on left, metrics on right,
                        # equal-size metrics side by side, Detail below the odds.
                        assert 'match confidence' in grid_fit['areas'],grid_fit
                        assert 'pick pick action' in grid_fit['areas'],grid_fit
                        assert grid_fit['pick']['right'] <= grid_fit['action']['left']+2,grid_fit
                        assert grid_fit['odds']['right'] <= 391,grid_fit
                        assert grid_fit['confidence']['right'] <= grid_fit['odds']['left']+2,grid_fit
                        assert grid_fit['odds']['bottom'] <= grid_fit['action']['top']+2,grid_fit
                        if os.getenv('BLINQ_SCREENSHOTS'):
                            out = Path(os.environ['BLINQ_SCREENSHOTS'])
                            out.mkdir(parents=True, exist_ok=True)
                            page.screenshot(path=str(out / 'mobile-predictions-review.png'), full_page=True)
                        assert page.locator('#insightShortcut svg').first.evaluate(
                            "(n)=>getComputedStyle(n).animationName"
                        ) == 'blinq-live-breathe'
                        page.locator('#bqm-more').click()
                        menu = page.locator('#bqm-dialog')
                        assert menu.is_visible()
                        comparator_locked = 'comparator-nav-locked' in (
                            page.locator('.reference-navigation [data-route="compare"]').get_attribute('class') or ''
                        )
                        expected_comparator_label = 'Porovnávač 🔒' if comparator_locked else 'Porovnávač'
                        assert menu.get_by_role('button', name=expected_comparator_label, exact=True).is_visible()
                        # A lock is shown only when the same configured comparator entitlement
                        # denies access; the drawer mirrors the desktop route state.
                        assert page.locator('.reference-navigation [data-route="compare"] .comparator-access-lock').count() == 1
                        assert menu.get_by_role('button', name='Moje skupiny', exact=False).count() > 0
                        assert menu.get_by_role('button', name='Môj účet', exact=True).is_visible()
                        page.get_by_role('button', name='Zavrieť menu').click()
                        page.locator('#profileButton').click()
                        assert page.locator('#bqm-account-panel').is_visible()
                        page.get_by_role('button', name='Zavrieť menu').click()
                    assert not errors, (width, errors)
                    print(f'Approved mobile header and bottom navigation at {width}px: PASS')
                    page.close()
                    continue
                # LIVE lock reflects actual member access; no change to icon size.
                live=page.locator('#insightShortcut')
                lock=page.locator('#insightShortcut .live-access-lock')
                assert live.get_attribute('data-upgrade-plan')=='elite',(width,'LIVE minimum')
                assert 'is-access-locked' in live.get_attribute('class'),(width,'LIVE access class')
                assert lock.is_visible(),(width,'missing LIVE padlock')
                # Real account access, not synthetic CSS: rookie has LIVE locked.
                page.locator('.header-top > .brand').click()
                assert page.locator('#bqm-dialog nav').get_by_role('button',name='Live radar 🔒',exact=True).is_visible(),(width,'LIVE menu access lock')
                assert page.locator('#bqm-menu-scrim').is_visible(),(width,'on-page menu scrim missing')
                menu_state=page.evaluate("""() => {
                    const menu=document.getElementById('bqm-dialog');
                    const scrim=document.getElementById('bqm-menu-scrim');
                    const box=menu.getBoundingClientRect();
                    const color=getComputedStyle(scrim).backgroundColor;
                    return {
                      nonModal: !menu.matches(':modal'),
                      mainVisible: !!document.getElementById('mainContent').getBoundingClientRect().height,
                      width: box.width, viewport:innerWidth,
                      scrimColor:color,
                      isInline: menu.dataset.anchor === 'brand',
                    };
                }""")
                assert menu_state['nonModal'] and menu_state['mainVisible'] and menu_state['isInline'],(width,menu_state)
                # Header icons are green, crown gold, and the two menu labels white.
                colors=page.evaluate("""() => {
                    const read=selector=>{
                        const el=document.querySelector(selector);
                        return el ? getComputedStyle(el).color : null;
                    };
                    return {
                        navigation:read('.header-top .reference-navigation[data-icon-navigation="1"] > .nav-icon-link'),
                        rocket:read('.header-top .header-actions > #bqm-projects'),
                        bell:read('.header-top .header-actions > #insightBell'),
                        crown:read('.header-top .header-actions > #topUpgradeButton'),
                        chevron:read('.header-top .brand-menu-chevron'),
                        menu:read('#bqm-dialog[open] nav > .bqm-navigation-switch'),
                    };
                }""")
                assert colors['navigation']=='rgb(94, 240, 167)',(width,colors)
                for icon in ('rocket','bell'):
                    assert colors[icon]=='rgb(94, 240, 167)',(width,icon,colors)
                assert colors['crown']=='rgb(239, 190, 67)',(width,colors)
                assert colors['chevron']=='rgb(245, 251, 248)',(width,colors)
                assert colors['menu']=='rgb(245, 251, 248)',(width,colors)
                assert menu_state['width'] < width,(width,'menu should not fill the page',menu_state)
                assert not menu_state['scrimColor'].endswith(', 1)'),(width,'scrim must preserve page context',menu_state)

                page.get_by_role('button',name='Zavrieť menu').click()
                page.wait_for_function("!document.getElementById('bqm-dialog').open")
                page.evaluate("""() => {mobileTest.state.feed.account.plan='elite';mobileTest.renderInsightBell();}""")
                page.locator('.header-top > .brand').click()
                assert page.locator('#bqm-dialog nav').get_by_role('button',name='Live radar',exact=True).is_visible(),(width,'LIVE menu unlock')
                # This was a real CI race: <dialog>.open becomes false before its
                # asynchronous 'close' event. ARIA must be correct in the SAME task.
                page.evaluate("""() => {
                    const dialog=document.getElementById('bqm-dialog');
                    dialog.querySelector('button[aria-label="Zavrieť menu"]').click();
                    if (dialog.open) throw Error('close button left menu open');
                    const brand=document.querySelector('.header-top > .brand');
                    if (brand.getAttribute('aria-expanded') !== 'false') {
                        throw Error('brand ARIA remained expanded after synchronous close');
                    }
                }""")
                page.wait_for_function("!document.getElementById('bqm-dialog').open")
                # A queued native close from a prior dialog instance must not
                # reset ARIA/focus if the member immediately reopens the menu.
                page.evaluate("""() => {
                    const dialog=document.getElementById('bqm-dialog');
                    const brand=document.querySelector('.header-top > .brand');
                    brand.click();
                    dialog.querySelector('button[aria-label="Zavrieť menu"]').click();
                    brand.click();
                    if (!dialog.open || brand.getAttribute('aria-expanded') !== 'true') {
                        throw Error('rapid close/reopen lost expanded menu');
                    }
                }""")
                page.wait_for_timeout(40)
                assert page.locator('#bqm-dialog').is_visible()
                assert page.locator('.header-top > .brand').get_attribute('aria-expanded')=='true'
                page.get_by_role('button',name='Zavrieť menu').click()
                page.wait_for_function("document.querySelector('.header-top > .brand').getAttribute('aria-expanded')==='false'")
                page.evaluate("""() => {mobileTest.state.feed.account.plan='rookie';mobileTest.renderInsightBell();}""")
                live_geom=page.evaluate("""() => {
                    const b=document.querySelector('#insightShortcut').getBoundingClientRect();
                    const l=document.querySelector('#insightShortcut .live-access-lock').getBoundingClientRect();
                    return {buttonWidth:b.width,lockWidth:l.width,lockHeight:l.height,
                      lockLeft:l.left,lockRight:l.right};
                }""")
                assert 11<=live_geom['lockWidth']<=16 and 11<=live_geom['lockHeight']<=16,(width,live_geom)
                assert live_geom['lockLeft']>=0 and live_geom['lockRight']<=width+2,(width,live_geom)
                # Approved tennis-ball icon must keep two unmistakable curved seams
                # on the actual header and its dormant mobile-navigation fallback.
                tennis_paths=page.evaluate("""() => {
                    const selectors=['.header-top .nav-icon-tennis',
                                     '.mobile-icon-nav [data-route="predictions"] svg'];
                    return selectors.map(q=>{
                        const svg=document.querySelector(q);
                        return svg ? [...svg.querySelectorAll('path')].map(p=>p.getAttribute('d')) : [];
                    });
                }""")
                assert len(tennis_paths)==2 and tennis_paths[0]==tennis_paths[1],(width,tennis_paths)
                assert len(tennis_paths[0])==2,(width,'expected two distinctive ball seams')
                # Real brand file opens the menu; there is no second hamburger.
                brand=page.locator('.header-top > .brand')
                assert brand.locator('img.brand-source-logo').get_attribute('src')=='/assets/blinq_logo.svg'
                assert page.locator('#bqm-toggle').is_hidden(),(width,'old hamburger still visible')
                assert brand.locator('.brand-menu-chevron').is_visible()
                assert brand.get_attribute('role')=='button'
                assert brand.get_attribute('aria-controls')=='bqm-dialog'
                assert brand.get_attribute('aria-expanded')=='false'
                assert page.locator('#profileButton').get_attribute('aria-controls')=='bqm-dialog'
                # Approved header: gold rocket instead of PP, no tile borders,
                # and no second navigation row on phones.
                assert page.locator('#bqm-projects svg.project-rocket-icon').count()==1,(width,'rocket icon missing')
                if width<=900:
                    assert page.locator('.mobile-icon-nav').is_hidden(),(width,'second mobile navigation row')
                    header_height=page.locator('.site-header').evaluate('(n)=>n.getBoundingClientRect().height')
                    assert header_height<=66,(width,header_height)
                    assert page.locator('.header-top .reference-navigation .nav-icon-link:visible').count()==3,(width,'primary icons missing')
                    # Worst-case icon density: LIVE and crown both available, plus project, bell, profile.
                    page.evaluate('''() => {
                        for (const id of ['insightShortcut','topUpgradeButton']) {
                            const node=document.getElementById(id);
                            node.dataset.mobileHeaderTestWasHidden=String(node.hidden);
                            node.hidden=false;
                        }
                    }''')
                    page.wait_for_timeout(60)
                    icon_fit=page.evaluate('''() => {
                        const selectors=['#bqm-toggle','.header-top>.brand',
                          '.header-top .reference-navigation [data-route="predictions"]',
                          '.header-top .reference-navigation [data-route="results"]',
                          '.header-top .reference-navigation [data-route="compare"]',
                          '#bqm-projects','#insightShortcut','#topUpgradeButton','#insightBell',
                          '#profileButton'];
                        const rects=selectors.map(selector=>({
                            selector,node:document.querySelector(selector)
                          })).filter(x=>x.node && !x.node.hidden && getComputedStyle(x.node).display!=='none')
                          .map(x=>({selector:x.selector,rect:x.node.getBoundingClientRect()}));
                        const overlap=rects.some((x,i)=>i>0 && x.rect.left < rects[i-1].rect.right-0.75);
                        return {overlap,
                            left:Math.min(...rects.map(x=>x.rect.left)),
                            right:Math.max(...rects.map(x=>x.rect.right)),
                            overflow:document.documentElement.scrollWidth-innerWidth,
                            visible:rects.map(x=>x.selector)};
                    }''')
                    assert len(icon_fit['visible'])==9,(width,icon_fit)
                    assert not icon_fit['overlap'],(width,icon_fit)
                    assert icon_fit['left']>=0 and icon_fit['right']<=width+1,(width,icon_fit)
                    assert icon_fit['overflow']<=2,(width,icon_fit)
                    # The chart and rocket are adjacent parts of ONE icon strip.
                    # Previously the auto margin left a large central hole.
                    seam=page.evaluate("""() => {
                        const left=document.querySelector('.header-top [data-route="compare"]').getBoundingClientRect();
                        const right=document.querySelector('#bqm-projects').getBoundingClientRect();
                        return right.left-left.right;
                    }""")
                    assert 0 <= seam <= 32,(width,'disconnected navigation groups',seam)
                    page.evaluate('''() => {
                        for (const id of ['insightShortcut','topUpgradeButton']) {
                            const n=document.getElementById(id);
                            n.hidden=n.dataset.mobileHeaderTestWasHidden==='true';
                            delete n.dataset.mobileHeaderTestWasHidden;
                        }
                    }''')
                    print(f'Mobile header full icon fit at {width}px: PASS')
                else:
                    styles=page.evaluate('''() => {
                        const selectors=['.reference-navigation[data-icon-navigation="1"] .nav-icon-link',
                            '.reference-topbar #bqm-projects','.reference-topbar #insightBell'];
                        return selectors.flatMap(s=>[...document.querySelectorAll(s)])
                            .filter(n=>!n.hidden).map(n=>({
                                id:n.id||n.getAttribute('data-route'),
                                width:n.getBoundingClientRect().width,
                                height:n.getBoundingClientRect().height,
                                border:getComputedStyle(n).borderTopWidth
                            }));
                    }''')
                    assert set(item['id'] for item in styles)=={
                        'predictions','ttNavLink','results','bracket','compare','bqm-projects','insightBell',
                    },(width,styles)
                    assert next(item for item in styles if item['id']=='bracket')['width']>0,(width,styles)
                    assert all(x['width']>=44 and x['height']>=44 and x['border']=='0px' for x in styles),(width,styles)
                    desktop_seam=page.evaluate("""() => {
                        const chart=document.querySelector('.header-top [data-route="compare"]').getBoundingClientRect();
                        const rocket=document.querySelector('#bqm-projects').getBoundingClientRect();
                        return rocket.left-chart.right;
                    }""")
                    assert 0 <= desktop_seam <= 24,(width,'desktop icon-strip gap',desktop_seam)
                if width<=900:
                    assert page.locator('#bqm-projects').is_visible()
                    assert page.locator('#bqm-projects').get_attribute('data-unread')=='1'
                    assert page.locator('#insightUnread').is_visible()
                    assert page.locator('#insightUnread').inner_text()=='1'
                    if width==390:
                        # LIVE counts unread published alerts, not active radar signals.
                        page.evaluate("""() => {
                            const h=mobileTest, s=h.state;
                            s.feed.account.plan='elite';
                            s.insights.push({id:'live-unread-test',read:false,type:'alert',audience_mode:'levels'});
                            s.userLiveRadarStatus={signals:4,candidates:7};
                            h.renderInsightBell();
                        }""")
                        assert lock.is_hidden(), 'eligible LIVE cannot display locked badge'
                        assert live.get_attribute('data-upgrade-plan') is None
                        assert 'is-access-locked' not in live.get_attribute('class')
                        assert abs(live.bounding_box()['width']-live_geom['buttonWidth'])<1
                        assert page.locator('#insightShortcutCount').is_visible()
                        assert page.locator('#insightShortcutCount').inner_text()=='1'
                        assert '1 neprečítaných' in page.locator('#insightShortcut').get_attribute('aria-label')
                        page.evaluate("""() => {
                            const h=mobileTest, s=h.state;
                            s.insights.find(item=>item.id==='live-unread-test').read=true;
                            h.renderInsightBell();
                        }""")
                        assert page.locator('#insightShortcutCount').is_hidden(), 'Radar signals must not masquerade as unread alerts'
                        page.evaluate("""() => {
                            const h=mobileTest, s=h.state;
                            s.insights=s.insights.filter(item=>item.id!=='live-unread-test');
                            s.userLiveRadarStatus=null;
                            s.feed.account.plan='rookie';
                            h.renderInsightBell();
                        }""")
                        assert lock.is_visible(), 'padlock must return for Rookie'
                        assert 'is-access-locked' in live.get_attribute('class')
                    geometry=page.evaluate('''() => {
                        const els=['.header-top>.brand','#bqm-projects','#insightBell','#profileButton'].map(s=>document.querySelector(s).getBoundingClientRect());
                        return {overlap:els.some((r,i)=>i&&r.left<els[i-1].right-1),overflow:document.documentElement.scrollWidth-innerWidth};
                    }''')
                    assert not geometry['overlap'],(width,geometry)
                    assert geometry['overflow']<=2,(width,geometry)
                    font_size=page.locator('.hub-match-player-main b').first.evaluate('(n)=>parseFloat(getComputedStyle(n).fontSize)')
                    assert font_size>=13
                    page.locator('#bqm-projects').click()
                    assert page.evaluate('groupCalls')==['one']
                    page.evaluate("mobileTest.state.feed.account.project_groups.push({id:'two',name:'Druhá skupina',joined:true,active:true});mobileTest.renderProjectGroupBar()")
                    page.wait_for_timeout(50)
                    page.locator('#bqm-projects').click()
                    page.get_by_role('button',name='Druhá skupina',exact=True).click()
                    assert page.evaluate('groupCalls')==['one','two']
                    page.locator('#profileButton').click()
                    assert page.locator('#bqm-dialog').is_visible()
                    assert page.locator('#bqm-account-panel').is_visible()
                    assert page.locator('#profileMenu').is_hidden()
                    assert page.locator('#bqm-dialog').get_by_role('button',name='Odhlásiť sa').is_visible()
                    page.get_by_role('button',name='Zavrieť menu').click()
                    page.wait_for_function("!document.getElementById('bqm-dialog').open")
                    if width==390 and os.getenv('BLINQ_SCREENSHOTS'):
                        out=Path(os.environ['BLINQ_SCREENSHOTS']);out.mkdir(parents=True,exist_ok=True)
                        page.screenshot(path=str(out/'mobile-predictions-review.png'),full_page=True)
                        page.locator('.header-top').screenshot(path=str(out/'mobile-header.png'))
                    page.evaluate('mobileTest.state.feed.account.project_groups=[];mobileTest.renderProjectGroupBar()')
                    page.wait_for_timeout(50)
                    assert not page.locator('#bqm-projects').is_visible()
                else:
                    assert page.locator('#bqm-projects').is_visible()
                    assert not page.locator('#projectGroupBar').is_visible()
                    assert not page.locator('#bqm-toggle').is_visible()
                    assert page.locator('#profileButton').is_visible()
                    assert page.locator('#bqm-projects').get_attribute('data-unread')=='1'
                    assert page.locator('#insightUnread').is_visible()
                    assert page.locator('#insightUnread').inner_text()=='1'
                    page.locator('#bqm-projects').click()
                    assert page.evaluate('groupCalls')==['one']
                page.evaluate("document.body.classList.add('blinq-admin');document.getElementById('telegramGroupsPanel').hidden=false")
                page.wait_for_timeout(50)
                assert page.locator('#bqm-toggle').is_hidden(),(width,'legacy hamburger returned in admin')
                assert brand.locator('.brand-menu-chevron').is_visible(),(width,'brand menu chevron missing')
                assert brand.get_attribute('role')=='button'
                # Admin uses the same complete icon strip as the public site:
                # 3 primary routes plus the existing project, LIVE, bell and avatar.
                admin_layout=page.evaluate("""() => {
                    const view = n => {
                        const r=n.getBoundingClientRect(),cs=getComputedStyle(n);
                        return {left:r.left,right:r.right,top:r.top,bottom:r.bottom,
                                visible:cs.display!=='none'&&cs.visibility!=='hidden'&&!n.hidden&&r.width>0&&r.height>0};
                    };
                    const header=view(document.querySelector('.site-header .header-top'));
                    const nav=[...document.querySelectorAll('.header-top .reference-navigation .nav-icon-link')]
                        .map(n=>({route:n.dataset.route||n.id,...view(n)}));
                    const actions=['#bqm-projects','#insightShortcut','#topUpgradeButton','#insightBell','#profileButton']
                        .map(s=>({selector:s,...view(document.querySelector(s))}));
                    const all=[...nav,...actions].filter(n=>n.visible).sort((a,b)=>a.left-b.left);
                    const overlap=all.some((r,i)=>i>0&&r.left<all[i-1].right-1);
                    const outside=all.some(r=>r.left<-1||r.right>innerWidth+1);
                    return {header,nav,actions,overlap,outside,viewport:innerWidth};
                }""")
                assert {'predictions','ttNavLink','results','compare'} <= {item['route'] for item in admin_layout['nav'] if item['visible']},(width,'admin navigation differs from the required routes',admin_layout)
                # Entitlement / group availability is authoritative; any control
                # that is not hidden must keep its public-header presence.
                for sel in ('#bqm-projects','#insightShortcut','#topUpgradeButton','#insightBell','#profileButton'):
                    icon_visible=next(a['visible'] for a in admin_layout['actions'] if a['selector']==sel)
                    expected=page.locator(sel).get_attribute('hidden') is None
                    assert icon_visible==expected,(width,'admin action visibility mismatch',sel,admin_layout)
                assert not admin_layout['overlap'] and page.evaluate('document.documentElement.scrollWidth <= innerWidth+2'),(width,'admin header icons overlap/overflow',admin_layout)
                page.evaluate("document.getElementById('bqm-projects').dataset.unread='12';document.getElementById('bqm-projects').classList.add('has-unread');document.getElementById('insightUnread').textContent='6';document.getElementById('insightUnread').hidden=false")
                assert page.locator('#bqm-projects').evaluate("n=>getComputedStyle(n,'::after').content")=='"12"'
                bell_box=page.locator('#insightBell').bounding_box()
                badge_box=page.locator('#insightUnread').bounding_box()
                assert badge_box and bell_box and badge_box['x']>=bell_box['x'] and badge_box['x']+badge_box['width']<=bell_box['x']+bell_box['width']+1,(width,bell_box,badge_box)
                upgrade=page.locator('#topUpgradeButton')
                assert upgrade.is_visible()==(upgrade.get_attribute('hidden') is None),(width,'upgrade visibility should follow entitlement')
                brand.click()
                assert page.locator('#bqm-dialog').is_visible()
                assert brand.get_attribute('aria-expanded')=='true'
                # The logo prioritizes navigation; the avatar prioritizes
                # the account. Order must be real DOM order, not CSS only.
                section_order=page.locator('#bqm-dialog nav').evaluate(
                    "n=>[...n.children].map(c=>c.classList[0])"
                )
                assert section_order==['bqm-navigation-switch','bqm-navigation-panel','bqm-account-switch','bqm-account-panel'],(width,section_order)
                assert page.locator('#bqm-navigation-panel').is_visible(),(width,'logo should open navigation')
                assert page.locator('#bqm-account-panel').is_hidden(),(width,'logo should keep account collapsed')
                assert page.locator('.bqm-navigation-switch').get_attribute('aria-expanded')=='true'
                # Use the configured main-page artwork with dark overlay, not a flat gradient.
                background=page.locator('#bqm-dialog').evaluate("(n)=>getComputedStyle(n).backgroundImage")
                assert 'url(' in background and 'gradient' in background,(width,'missing home-page artwork',background)
                root_text=page.locator('#bqm-dialog nav').inner_text()
                assert 'Výsledky' in root_text,(width,root_text)
                assert page.locator('#bqm-navigation-panel').get_by_role(
                    'button',name='Pavúk turnaja',exact=True
                ).is_visible(),(width,root_text)
                # Locked LIVE must show the same padlock as its header button.
                page.get_by_role('button',name='Zavrieť menu').click()
                page.wait_for_function("!document.getElementById('bqm-dialog').open")
                page.evaluate("""() => {
                    const n=document.getElementById('insightShortcut');
                    n.hidden=false;
                    n.dataset.upgradePlan='pro';
                    n.classList.add('is-access-locked');
                }""")
                brand.click()
                assert page.locator('#bqm-dialog nav').get_by_role('button',name='Live radar 🔒',exact=True).is_visible(),width
                page.get_by_role('button',name='Zavrieť menu').click()
                page.wait_for_function("!document.getElementById('bqm-dialog').open")
                page.evaluate("""() => {
                    const n=document.getElementById('insightShortcut');
                    delete n.dataset.upgradePlan;
                    n.classList.remove('is-access-locked');
                }""")
                brand.click()
                assert page.locator('#bqm-dialog nav').get_by_role('button',name='Live radar',exact=True).is_visible(),width
                root_text=page.locator('#bqm-dialog nav').inner_text()
                assert 'Môj účet' in root_text,(width,root_text)
                assert not page.locator('#bqm-account-panel').is_visible()
                for unwanted in ('Profil a nastavenia', 'Odhlásiť sa', 'Jazyk'):
                    assert unwanted not in root_text,(width,root_text)
                page.get_by_role('button',name='Zavrieť menu',exact=True).click()
                page.wait_for_function("document.querySelector('.header-top > .brand').getAttribute('aria-expanded')==='false'")
                assert brand.get_attribute('aria-expanded')=='false'
                if width==390:
                    brand.focus()
                    page.keyboard.press('Space')
                    assert page.locator('#bqm-dialog').is_visible(), 'logo must support keyboard space'
                    page.keyboard.press('Escape')
                    assert not page.locator('#bqm-dialog').is_visible()
                page.locator('#profileButton').click()
                assert page.locator('#bqm-dialog').is_visible()
                avatar_section_order=page.locator('#bqm-dialog nav').evaluate(
                    "n=>[...n.children].map(c=>c.classList[0])"
                )
                assert avatar_section_order==['bqm-account-switch','bqm-account-panel','bqm-navigation-switch','bqm-navigation-panel'],(width,avatar_section_order)
                assert page.locator('.bqm-account-switch').get_attribute('aria-expanded')=='true'
                assert page.locator('#profileMenu').is_hidden(),(width,'old profile dropdown must stay closed')
                assert page.locator('#bqm-account-panel').is_visible()
                assert page.locator('#bqm-navigation-panel').is_hidden(),(width,'avatar should collapse navigation by default')
                assert page.locator('.bqm-navigation-switch').get_attribute('aria-expanded')=='false'
                # Users can switch between sections without navigating away.
                page.locator('.bqm-navigation-switch').click()
                assert page.locator('#bqm-navigation-panel').is_visible()
                assert page.locator('#bqm-account-panel').is_hidden()
                page.locator('.bqm-account-switch').click()
                assert page.locator('#bqm-navigation-panel').is_hidden()
                assert page.locator('#bqm-account-panel').is_visible()
                assert page.locator('#bqm-dialog .bqm-account-switch').get_attribute('aria-expanded')=='true'
                assert page.locator('#profileButton').get_attribute('aria-expanded')=='true'
                menu_box=page.locator('#bqm-dialog').bounding_box()
                assert menu_box and menu_box['y'] >= 0 and menu_box['y']+menu_box['height'] <= 850,(width,menu_box)
                for label in ('Profil a nastavenia', 'Odhlásiť sa', 'Upgrade', 'Komunita', 'Jazyk'):
                    assert page.locator('#bqm-account-panel').get_by_role('button',name=label,exact=True).is_visible(),(width,label)
                if width == 1440:
                    account_box=page.locator('#bqm-dialog').bounding_box()
                    assert account_box['x'] > 750,(width,'account menu should anchor near avatar',account_box)
                page.locator('#bqm-account-panel').get_by_role('button',name='Jazyk',exact=True).click()
                assert page.locator('#bqm-dialog').is_visible()
                assert page.locator('#bqm-dialog').get_by_role('button',name='SK',exact=True).is_visible()
                page.get_by_role('button',name='← Môj účet',exact=True).click()
                assert page.locator('#bqm-account-panel').is_visible()
                assert page.locator('#profileMenu').is_hidden()
                if width==1440 and os.getenv('BLINQ_SCREENSHOTS'):
                    page.locator('.site-header').screenshot(path=str(Path(os.environ['BLINQ_SCREENSHOTS'])/'admin-header-review.png'))
                assert not errors,(width,errors)
                page.close()
            print('Unified logo/avatar menu, account accordion, unchanged icons and badges: PASS')
        finally:
            browser.close()

if __name__=='__main__':main()
