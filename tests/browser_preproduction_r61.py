"""Offline layout/photo regression: no requests reach an external service."""
import os
from pathlib import Path
from urllib.parse import urlparse

from playwright.sync_api import sync_playwright
from browser_runtime_r43 import WEB, ORIGIN, static_route, browser_path


def route_request(route):
    if urlparse(route.request.url).path == '/app.js':
        source = (WEB / 'app.js').read_text(encoding='utf-8').replace('  boot();', '''
  window.releaseTest={state,renderDailyHub,renderDashboardKpis,renderTelegramGroupsPanel,buildDemoMatch,playerPhotoSource,playerAvatarHtml};
  boot();''')
        route.fulfill(content_type='application/javascript', body=source)
    else:
        static_route(route)


def main():
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True, executable_path=os.getenv('BLINQ_BROWSER') or browser_path())
        try:
            for width in (390, 768, 1440, 1920):
                page = browser.new_page(viewport={'width': width, 'height': 1000})
                page.route('**/*', route_request)
                errors = []
                page.on('pageerror', lambda error: errors.append(str(error)))
                page.goto(ORIGIN+'/index.html?lang=sk', wait_until='networkidle')
                page.wait_for_function('releaseTest.state.ui && document.querySelector(".dashboard-kpi")')
                # boot() may remove the splash as soon as the feed loads.
                # Probe the actual stylesheet using a temporary matching node.
                loader_background = page.evaluate('''() => {
                    const splash=document.createElement('div');
                    splash.className='boot-splash boot-splash-tennis';
                    document.body.append(splash);
                    const background=getComputedStyle(splash).backgroundImage;
                    splash.remove();
                    return background;
                }''')
                assert loader_background == 'none', (width, loader_background)  # one plain colour, as the installed app
                # Login watermark remains deliberately independent of home.
                assert 'blinq_logo.svg' in page.evaluate('''() => {
                    const dialog=document.querySelector('#authDialog');
                    const wasOpen=dialog.hasAttribute('open');
                    if(!wasOpen)dialog.setAttribute('open','');
                    const image=getComputedStyle(dialog,'::after').backgroundImage;
                    if(!wasOpen)dialog.removeAttribute('open');
                    return image;
                }''')
                # Both views must resolve the exact same green artwork and
                # overlay; this prevents another conflicting loader-only override.
                login_background = page.evaluate('''() => {
                    const dialog=document.querySelector('#authDialog');
                    const wasOpen=dialog.hasAttribute('open');
                    if(!wasOpen)dialog.setAttribute('open','');
                    const background=getComputedStyle(dialog).backgroundImage;
                    if(!wasOpen)dialog.removeAttribute('open');
                    return background;
                }''')
                assert 'blinq_page_background.webp' in login_background, (width, login_background)
                # Verify the existing animation frame receives the shared site
                # background, including if the boot JS already removed splash.
                assert page.evaluate('''() => {
                  let splash=document.querySelector('#bootSplash'),temporary=false;
                  if(!splash){splash=document.createElement('div');splash.className='boot-splash boot-splash-tennis';document.body.append(splash);temporary=true;}
                  const image=getComputedStyle(splash).backgroundImage;
                  if(temporary)splash.remove();
                  return image.includes('blinq_page_background.webp');
                }'''), width
                page.evaluate('''() => {
                  document.querySelector('#bootSplash')?.remove();
                  document.querySelector('#appShell').hidden=false;
                  document.querySelector('#cookieConsent')?.remove();
                  document.querySelectorAll('dialog[open]').forEach(d=>d.close());
                  const t=releaseTest;
                  t.state.feed.account={plan:'rookie',status:'active'};
                  t.state.ui.dashboard.match_detail.plans.rookie=false;
                  t.state.feed.daily_picks=[t.buildDemoMatch(0,'top_daily')];
                  t.state.feed.entitlements={sections:{daily:{enabled:true,total:1,returned:1,blur_remaining:false},ace:{enabled:true,total:3,returned:0,locked_count:3,display_state:'blurred'}}};
                  t.state.ui.telegram_groups.groups.push({...t.state.ui.telegram_groups.groups[0],id:'test-third',title:'BlinQ Updates',description:'Dlhší opis komunity pre kontrolu spoločnej výšky a zarovnania tlačidiel.'});
                  t.state.dailyHubTab='daily';
                  t.renderDailyHub();t.renderDashboardKpis();t.renderTelegramGroupsPanel();
                }''')
                page.wait_for_timeout(150)
                # Desktop and mobile use the same delicately framed hero. The
                # managed image crop/copy and hero height stay unchanged.
                hero_frame=page.locator('#dashboardHero').evaluate(
                    "(e)=>({radius:getComputedStyle(e).borderRadius, "
                    "style:getComputedStyle(e).borderTopStyle, "
                    "width:getComputedStyle(e).borderTopWidth})"
                )
                assert hero_frame['radius']==('11px' if width<=600 else '16px'), (width,hero_frame)
                assert hero_frame['style']=='solid' and hero_frame['width']=='1px', (width,hero_frame)
                assert page.evaluate('document.documentElement.scrollWidth <= innerWidth+1'), width
                core_selectors = ['#dashboardKpis','#dailyHub']
                boxes = [page.locator(s).bounding_box() for s in core_selectors]
                assert all(boxes), (width, core_selectors, boxes)
                assert max(b['x'] for b in boxes)-min(b['x'] for b in boxes) <= 1, (width, boxes)
                assert max(b['width'] for b in boxes)-min(b['width'] for b in boxes) <= 1, (width, boxes)
                telegram_box = page.locator('#telegramGroupsPanel').bounding_box()
                assert telegram_box, width
                if width <= 900:
                    # PR #271 uses a deliberate 12px inset for the community panel
                    # and replaces the legacy footer/navigation with the mobile shell.
                    assert abs(telegram_box['x'] - (boxes[0]['x'] + 12)) <= 1, (width, boxes[0], telegram_box)
                    assert abs(telegram_box['width'] - (boxes[0]['width'] - 24)) <= 1, (width, boxes[0], telegram_box)
                    # 2026-11-25 owner: footer is visible on mobile too.
                    assert page.locator('.site-footer').bounding_box(), width
                else:
                    footer_box = page.locator('.site-footer').bounding_box()
                    assert footer_box, width
                    aligned_boxes = boxes + [telegram_box, footer_box]
                    assert max(b['x'] for b in aligned_boxes)-min(b['x'] for b in aligned_boxes) <= 1, (width, aligned_boxes)
                    assert max(b['width'] for b in aligned_boxes)-min(b['width'] for b in aligned_boxes) <= 1, (width, aligned_boxes)
                cards = page.locator('#dashboardKpis .dashboard-kpi')
                assert cards.count() == 4, (width, cards.count())
                sizes = [cards.nth(i).bounding_box() for i in range(4)]
                assert all(sizes), (width, sizes)
                assert max(b['width'] for b in sizes)-min(b['width'] for b in sizes) <= 1
                if 600 < width <= 1100:
                    # Tablet keeps its existing two-by-two layout.
                    assert abs(sizes[0]['y'] - sizes[1]['y']) <= 1, (width, sizes)
                    assert abs(sizes[2]['y'] - sizes[3]['y']) <= 1, (width, sizes)
                    assert sizes[2]['y'] > sizes[0]['y'], (width, sizes)
                    assert abs(sizes[0]['x'] - sizes[2]['x']) <= 1, (width, sizes)
                    assert abs(sizes[1]['x'] - sizes[3]['x']) <= 1, (width, sizes)
                else:
                    # Desktop and the compact phone strip show all four values.
                    assert len({b['y'] for b in sizes}) == 1, (width, sizes)
                if width <= 900:
                    inset = 3 if width <= 600 else 12
                    assert abs(sizes[0]['x'] - (boxes[0]['x'] + inset)) <= 1, (width, boxes[0], sizes)
                    assert abs((sizes[-1]['x'] + sizes[-1]['width']) - (boxes[0]['x'] + boxes[0]['width'] - inset)) <= 1, (width, boxes[0], sizes)
                else:
                    assert abs(sizes[-1]['x']+sizes[-1]['width']-boxes[0]['x']-boxes[0]['width']) <= 1
                if width <= 600:
                    assert 'blinq_mobile_court.webp' in page.locator('body').evaluate('(e)=>getComputedStyle(e,"::before").backgroundImage')
                else:
                    assert page.locator('body').evaluate('(e)=>getComputedStyle(e).backgroundImage') == login_background
                # Homepage has no global, hero, footer or prediction watermarks.
                assert page.locator('#dashboardHero').evaluate(
                    '(e) => getComputedStyle(e, "::after").display'
                ) == 'none'
                assert page.locator('#dashboardHero .slot-watermark').count() == 0
                assert page.locator('.anti-share-watermarks:visible').count() == 0
                match_cell = page.locator('#dailyHubBody tr:not(.hub-row-locked) .hub-match-cell').first
                assert match_cell.count() == 1, width
                assert match_cell.evaluate(
                    '(e) => getComputedStyle(e, "::after").content'
                ) == 'none'
                loader = page.locator('#bootSplash')
                # The preproduction harness removes bootSplash above; confirm
                # the deployed CSS rule itself still references shared artwork.
                css_source = (WEB / 'blinq-app.css').read_text(encoding='utf-8')
                assert 'visual revision home-wm-20260924' in css_source
                button = page.locator('.hub-detail.is-locked').first
                assert button.is_visible(), (width, page.locator('#dailyHub').inner_text(), page.locator('#dailyHubBody').inner_html())
                assert button.evaluate('(e)=>getComputedStyle(e).flexDirection') == 'row'
                assert button.evaluate('(e)=>getComputedStyle(e).display') == 'inline-flex'
                label, icon = [button.locator(s).bounding_box() for s in ('span','i')]
                assert abs(label['y']+label['height']/2-icon['y']-icon['height']/2) <= 1
                assert page.locator('#appShell').evaluate('(e)=>getComputedStyle(e,"::after").display') == 'none'
                assert page.locator('#dashboardHero').evaluate('(e)=>getComputedStyle(e,"::after").content') == 'none'
                assert page.locator('#dashboardHero .slot-watermark').count() == 0
                assert page.locator('.site-footer .footer-watermark-logo').count() == 0
                match = page.locator('#dailyHubBody tr:not(.hub-row-locked) .hub-match-cell').first
                assert match.count(), (width, page.locator('#dailyHubBody').inner_html())
                assert match.evaluate('(e)=>getComputedStyle(e,"::after").content') == 'none', width
                assert button.locator('svg').count() == 1
                # Safe versioned local photos must survive both source selection
                # and avatar rendering; no malformed second question mark.
                page.evaluate('''() => {
                  const t=releaseTest, photo=t.playerPhotoSource(null,{photo_url:'/assets/players/42.webp?v=1'});
                  if(!photo)throw Error('versioned photo discarded');
                  const markup=t.playerAvatarHtml(photo,'Player','ATP');
                  if(!markup.includes('42.webp?v=1&amp;p=736-r61'))throw Error(markup);
                  if(t.playerPhotoSource(null,{photo_url:'/assets/../secret.png'}))throw Error('unsafe photo accepted');
                }''')
                if os.getenv('BLINQ_SCREENSHOTS'):
                    dest=Path(os.environ['BLINQ_SCREENSHOTS']);dest.mkdir(parents=True,exist_ok=True)
                    page.screenshot(path=str(dest/f'dashboard-{width}.png'),full_page=True)
                page.evaluate('''() => {
                  releaseTest.state.feed.daily_picks=[];
                  releaseTest.state.feed.entitlements.sections.daily={enabled:true,total:0,returned:0,blur_remaining:false};
                  releaseTest.renderDailyHub();
                }''')
                assert page.locator('#dailyHubEmpty').is_visible()
                assert page.locator('#dailyHubEmpty').evaluate('(e)=>parseFloat(getComputedStyle(e).fontSize)') >= 14
                assert not errors, errors
                page.close()
                print(f'PASS preproduction browser regression at {width}px')
        finally:
            browser.close()


if __name__ == '__main__':
    main()
