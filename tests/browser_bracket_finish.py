"""Offline Chromium checks for the completed tournament bracket.

Run directly: python tests/browser_bracket_finish.py --out /tmp/blinq-bracket-qa
Every request is intercepted; the synthetic draw never calls Azure, Firebase,
the canonical database, or a paid provider. Screenshots are internal QA evidence.
"""
from __future__ import annotations

import argparse
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import re
import subprocess
import traceback
from urllib.parse import urlparse

from playwright.sync_api import sync_playwright

from browser_runtime_r43 import ORIGIN, WEB, browser_path, static_route


FIXTURE = json.loads((Path(__file__).parent / "fixtures/bracket/knockout.json").read_text())
SETUP = """data => {
    window.fixture = data;
    window.apiCalls = 0;
    window.compareCalls = 0;
    window.detailCalls = 0;
    window.BlinqAuth = {tournamentBrackets: async () => {
        window.apiCalls += 1;
        return structuredClone(window.fixture);
    }};
    window.comparison = {
        allowed: () => true,
        accessMessage: () => 'Analýza nie je dostupná.',
        context: match => ({tour:match.analysis_context?.tour, surface:match.analysis_context?.surface, bestOf:match.analysis_context?.best_of}),
        load: async () => { window.compareCalls += 1; return {message:'Testovacia analýza'}; },
        render: (host, result) => { host.textContent = result.message; }
    };
    window.openBracket = () => window.BlinqBracket.open(document.querySelector('#host'),
        [{event_id:'9001', market:'match_winner', selection:'Jannik Sinner'}],
        () => { window.detailCalls += 1; }, window.comparison);
    return window.openBracket();
}"""


def page_for(browser, width=1440, *, skin=False, lang="sk"):
    context = browser.new_context(viewport={"width": width, "height": 1000},
                                  device_scale_factor=1, reduced_motion="reduce")
    styles = '<link rel="stylesheet" href="/bracket.css">'
    if skin:
        index = (WEB / "index.html").read_text()
        styles = "\n".join(re.findall(r'<link\b[^>]*rel="stylesheet"[^>]*>', index))
    html = f"""<!doctype html><html lang="{lang}"><head>
        <meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
        {styles}
        <style>
          *{{box-sizing:border-box}}body{{margin:0;font:14px/1.45 system-ui;color:#ebfff7;
          background:#031a14 url('/assets/blinq_page_background.webp') center/cover fixed}}
          .qa-shell{{width:calc(100% - 32px);max-width:1160px;margin:24px auto;min-width:0}}
          #host{{min-width:0;width:100%;padding:16px}}
          @media(max-width:600px){{.qa-shell{{width:calc(100% - 16px);margin:8px auto}}#host{{padding:8px}}}}
        </style></head><body id="blinqPremium" class="blinq-route" data-current-route="bracket">
        <main class="qa-shell"><section id="host" class="route-panel"></section></main>
        <script src="/bracket.js"></script></body></html>"""
    network = []

    def route_request(route):
        url = route.request.url
        if url == ORIGIN + "/bracket-finish-test":
            return route.fulfill(content_type="text/html; charset=utf-8", body=html)
        if urlparse(url).netloc != urlparse(ORIGIN).netloc:
            network.append(url)
            return route.fulfill(status=403, body="External requests disabled in bracket QA")
        return static_route(route)

    context.route("**/*", route_request)
    page = context.new_page()
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.goto(ORIGIN + "/bracket-finish-test")
    page.set_default_timeout(3000)
    return context, page, errors, network


def render(page, fixture=None):
    page.evaluate(SETUP, deepcopy(FIXTURE if fixture is None else fixture))
    page.wait_for_function("!document.querySelector('.bracket-status[role=status]') || document.querySelector('.bracket-panel')")


def box_center(box):
    return box["y"] + box["height"] / 2


def check_no_errors(errors, network):
    assert not errors, errors
    assert not network, network


def normalized_text(locator):
    return re.sub(r'\s+', ' ', locator.inner_text()).strip()


def slot_for(page, match_id):
    return page.locator(f'.bracket-match-slot[data-match-id="{match_id}"]')


def assert_prediction_times(saved, *_ignored):
    """#2202: internal freeze/storage times, model version and source are never shown."""
    assert saved.locator('time[data-prediction-time]').count() == 0
    assert saved.locator('details.bracket-forecast-evidence').count() == 0
    for label in ('Uzamknuté', 'Uložené', 'Podrobnosti záznamu', 'Zdroj'):
        assert saved.get_by_text(label, exact=True).count() == 0
    assert 'demo-7.2.1' not in saved.inner_text()

def tournament_strip_case(browser, width):
    context, page, errors, network = page_for(browser, width)
    try:
        fixture = deepcopy(FIXTURE)
        fixture['tournaments'] = [
            dict(FIXTURE['tournaments'][0], id=str(i), name=f'ITF {i:02} · Bratislava')
            for i in range(18)
        ]
        render(page, fixture)
        bar = page.locator('.bracket-tournaments')
        tabs = bar.get_by_role('tab')
        target = tabs.nth(10)
        bar.evaluate("""bar => bar.scrollLeft = bar.children[10].offsetLeft -
            bar.children[0].offsetLeft - bar.clientWidth + bar.children[10].offsetWidth + 18""")
        start = target.bounding_box()
        x, y = start['x'] + start['width'] * .75, box_center(start)
        page.mouse.click(x, y)
        page.evaluate('() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)))')
        assert target.get_attribute('aria-selected') == 'true'
        assert target.evaluate('(node,[x,y])=>document.elementFromPoint(x,y)===node', [x,y])
        assert abs(target.bounding_box()['x'] - start['x']) <= 1
        assert abs(target.bounding_box()['y'] - start['y']) <= 1
        for key, index in [('ArrowLeft', 9), ('End', 17), ('Home', 0), ('ArrowLeft', 17)]:
            page.keyboard.press(key)
            assert tabs.nth(index).evaluate("""node => {
                const b=node.getBoundingClientRect(), f=node.parentElement.getBoundingClientRect();
                return document.activeElement===node && node.getAttribute('aria-selected')==='true'
                    && b.left>=f.left-1 && b.right<=f.right+1;
            }""")
        assert not errors and not network
        return {'width': width, 'pointer_stable': True}
    finally:
        context.close()


def layout_case(browser, width, out, skin=False):
    context, page, errors, network = page_for(browser, width, skin=skin)
    try:
        render(page)
        assert page.locator('.bracket-round').count() == 3
        assert page.locator('.bracket-match-slot').count() == 7
        page.wait_for_function("document.querySelectorAll('.bracket-link').length === 6")
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1"), "Page overflows horizontally"
        names = page.locator('.bracket-round h2').all_text_contents()
        assert any('Štvrťfinále' in name for name in names), names
        assert any('Semifinále' in name for name in names), names
        assert any('Finále' in name for name in names), names
        if width == 1440:
            viewport = page.locator('.bracket-viewport').bounding_box()
            for box in page.locator('.bracket-round').evaluate_all("nodes=>nodes.map(n=>{let r=n.getBoundingClientRect();return {x:r.x,right:r.right}})"):
                assert box['x'] >= viewport['x'] - 1 and box['right'] <= viewport['x'] + viewport['width'] + 1, (viewport, box)
        else:
            actions = page.locator('.bracket-match-slot .bracket-analysis-action')
            assert actions.count() == 7
            assert all(height >= 44 for height in actions.evaluate_all('nodes=>nodes.map(n=>n.getBoundingClientRect().height)'))
            nav = page.locator('.bracket-round-nav')
            final = nav.get_by_role('button', name=re.compile('Finále'))
            final.click()
            page.wait_for_function("document.querySelector('.bracket-viewport').scrollLeft > 100")
            viewport = page.locator('.bracket-viewport').bounding_box()
            last = page.locator('.bracket-round').last.bounding_box()
            assert last['x'] >= viewport['x'] - 2 and last['x'] + last['width'] <= viewport['x'] + viewport['width'] + 2, (last, viewport)
            final.press('Home')
            assert nav.get_by_role('button').first.evaluate('node=>document.activeElement===node'), 'Home must focus first round'
            nav.get_by_role('button').first.press('ArrowRight')
            assert nav.get_by_role('button').nth(1).evaluate('node=>document.activeElement===node'), 'ArrowRight must focus next round'
            compact = page.locator('.bracket-round').nth(1)
            metrics = compact.evaluate('''round => {
                const list = round.querySelector('.bracket-round-matches').getBoundingClientRect();
                const [a,b] = [...round.querySelectorAll('.bracket-match-slot')].map(x => x.getBoundingClientRect());
                const frame = round.closest('.bracket-viewport').getBoundingClientRect();
                return {firstGap:a.top-list.top, secondGap:b.top-a.bottom, bottomGap:frame.bottom-b.bottom};
            }''')
            assert 0 <= metrics['firstGap'] <= 1, metrics
            assert 8 <= metrics['secondGap'] <= 18, metrics
            assert 0 <= metrics['bottomGap'] <= 22, metrics
            assert page.locator('.bracket-link').first.is_hidden(), 'Desktop alignment lines hide in phone round view'
            nav.get_by_role('button').last.click()
            assert page.locator('.bracket-round').last.locator('.bracket-match').is_visible()
            first_card = page.locator('.bracket-round').first.locator('.bracket-match').first
            first_card.focus()
            assert nav.get_by_role('button').first.get_attribute('aria-current') == 'step'
            assert page.locator('.bracket-viewport').evaluate('node=>node.scrollTop') == 0
            nav.get_by_role('button').nth(1).click()
        page.screenshot(path=str(out / f'bracket-{width}{"-skin" if skin else ""}.png'), full_page=True)
        check_no_errors(errors, network)
        return {"width": width, "skin": skin, "matches": 7, "explicit_connections": 6, "body_overflow": 0}
    finally:
        context.close()


def geometry_case(browser, out):
    context, page, errors, network = page_for(browser)
    try:
        render(page)
        page.wait_for_function("document.querySelectorAll('.bracket-link').length === 6")
        edges = page.locator('.bracket-link').evaluate_all("nodes=>nodes.map(n=>[n.dataset.from,n.dataset.to])")
        expected = [(match['id'], match['parent_id'])
                    for round_ in FIXTURE['tournaments'][0]['draws'][0]['rounds']
                    for match in round_['matches'] if match['parent_id']]
        assert sorted(map(tuple, edges)) == sorted(expected), edges
        columns = page.locator('.bracket-round')
        boxes = [column.locator('.bracket-match').all() for column in columns.all()]
        centers = [[box_center(card.bounding_box()) for card in cards] for cards in boxes]
        for parent, children in [(centers[1][0], centers[0][:2]), (centers[1][1], centers[0][2:]), (centers[2][0], centers[1])]:
            assert abs(parent - sum(children) / len(children)) <= 3, centers
        row = page.locator('.bracket-winner').first
        colors = row.evaluate("node => ({name:getComputedStyle(node.firstElementChild).color,score:getComputedStyle(node.querySelector('.bracket-score')).color})")
        assert colors['name'] == colors['score'], colors
        assert colors['name'] != page.locator('.bracket-player:not(.bracket-winner)').first.evaluate('node=>getComputedStyle(node).color')
        assert re.sub(r'\s+', ' ', row.locator('.bracket-score').inner_text()).strip() == '6 7'
        check_no_errors(errors, network)
        return {"parent_alignment_max_error_px": 3, "winner_name_and_score": colors['name']}
    finally:
        context.close()


def partial_case(browser, out):
    context, page, errors, network = page_for(browser)
    try:
        fixture = deepcopy(FIXTURE)
        draw = fixture['tournaments'][0]['draws'][0]
        draw['partial'] = True
        for round_ in draw['rounds']:
            for match in round_['matches']:
                match['parent_id'] = ''
        render(page, fixture)
        assert page.locator('.bracket-link').count() == 0, 'Unknown advancement must never be inferred by index'
        assert page.locator('.bracket-round-toolbar + .bracket-round-context + .bracket-viewport').count() == 1
        assert page.locator('.bracket-round-context.bracket-partial').inner_text() == (
            'Neúplný žreb · zobrazené sú dostupné zápasy'
        )
        draw['rounds'] = draw['rounds'][1:]
        final = draw['rounds'][1]['matches'][0]
        final.update(id='final-slot', event_id='', pending_slot=True, players=[{}, {}])
        final.pop('prediction', None)
        for match in draw['rounds'][0]['matches']:
            match['parent_id'] = 'final-slot'
        # This reduced test draw now contains one recorded semifinal, one
        # without a prediction, and an unassigned final slot (not a match).
        fixture['tournaments'][0]['prediction_summary'] = {
            'correct': 1, 'incorrect': 0, 'evaluated': 1, 'pending': 0,
            'excluded': 0, 'recorded': 1, 'without_prediction': 1, 'rate': 1,
            'first_frozen_at': '2026-11-28T08:05:00+00:00',
            'last_frozen_at': '2026-11-28T08:05:00+00:00',
        }
        fixture['tournaments'][0]['tournament_stats'] = []
        render(page, fixture)
        assert page.locator('.bracket-link').count() == 2
        assert page.locator('.bracket-match-pending').count() == 1
        assert page.locator('.bracket-match-pending').evaluate("node=>node.tagName!=='BUTTON'")
        assert page.locator('.bracket-match-slot .bracket-analysis-action').count() == 2
        assert slot_for(page, 'final-slot').locator('.bracket-forecast').count() == 0
        draw['rounds'] = []
        render(page, fixture)
        assert page.get_by_text('Neúplný žreb · zápasy ešte neboli zverejnené.', exact=True).is_visible()
        assert page.locator('.bracket-legend').count() == 0
        check_no_errors(errors, network)
        return {"unknown_connections": 0, "verified_pending_connections": 2}
    finally:
        context.close()


def predictions_case(browser, width, out):
    context, page, errors, network = page_for(browser, width)
    try:
        render(page)
        summary = page.get_by_role('region', name='Úspešnosť predikcií v turnaji')
        summary.wait_for(state='visible')
        assert normalized_text(summary.locator('.bracket-summary-rate')) == '75,0 %'
        assert summary.get_by_text('3 správne zo 4', exact=True).is_visible()
        assert summary.get_by_text('Úspešnosť predikcií', exact=True).is_visible()
        assert summary.get_by_text('Bez predikcie: 1', exact=True).is_visible()
        for outcome, count in [('correct', 3), ('incorrect', 1), ('pending', 1), ('excluded', 1)]:
            assert summary.locator(f'.bracket-summary-count.bracket-outcome-{outcome} dd').inner_text() == str(count)

        assert page.locator('.bracket-match-slot .bracket-forecast-probability').count() == 6
        first = slot_for(page, 'qf1')
        assert first.locator('.bracket-forecast-name').inner_text() == 'Jannik Sinner'
        assert normalized_text(first.locator('.bracket-forecast-probability')) == '72,4 %'
        assert first.get_by_text('✓ Správna', exact=True).is_visible()
        incorrect = slot_for(page, 'qf2')
        assert incorrect.locator('.bracket-forecast-name').inner_text() == 'Alex de Minaur'
        assert incorrect.locator('.bracket-winner .bracket-player-name').inner_text() == 'Taylor Fritz'
        assert incorrect.get_by_text('× Nesprávna', exact=True).is_visible()
        assert incorrect.locator('.bracket-forecast-name').evaluate('node=>getComputedStyle(node).color') != \
            incorrect.locator('.bracket-winner .bracket-player-name').evaluate('node=>getComputedStyle(node).color'), \
            'The predicted player must not borrow the actual winner highlight'
        excluded = slot_for(page, 'qf3').locator('.bracket-forecast-state')
        assert excluded.inner_text() == 'Nezapočítané'
        assert 'skrečom' in excluded.get_attribute('title')
        pending = slot_for(page, 'final')
        assert pending.get_by_text('Čaká na výsledok', exact=True).is_visible()
        assert normalized_text(pending.locator('.bracket-forecast-probability')) == '57,2 %'
        missing = slot_for(page, 'sf2')
        assert missing.get_by_text('Bez predikcie', exact=True).is_visible()
        assert missing.locator('.bracket-forecast-probability').count() == 0
        assert page.evaluate('window.compareCalls') == 0, 'Saved predictions must render without a current comparator request'

        # Opening today's comparator on a completed match never creates or
        # replaces a missing historical prediction.
        if width <= 600:
            page.get_by_role('button', name='Semifinále', exact=True).click()
            page.wait_for_function("document.querySelector('.bracket-viewport').scrollLeft > 100")
        missing.locator('.bracket-analysis-action').click()
        analysis = page.get_by_role('dialog', name='Predikcia', exact=True)
        analysis.get_by_text('Testovacia analýza', exact=True).wait_for(state='visible')
        page.keyboard.press('Escape')
        analysis.wait_for(state='detached')
        assert missing.get_by_text('Bez predikcie', exact=True).is_visible()
        assert missing.locator('.bracket-forecast-probability').count() == 0
        assert page.evaluate('window.fixture.tournaments[0].draws[0].rounds[1].matches[1].prediction === undefined')
        assert page.evaluate('window.compareCalls') == 1

        page.get_by_role('button', name='Štatistiky turnaja', exact=True).click()
        stats = page.get_by_role('dialog', name='Štatistiky turnaja', exact=True)
        stats.wait_for(state='visible')
        assert stats.get_by_text('3 z 4 vyhodnotených', exact=True).is_visible()
        assert '75,0 %' in normalized_text(stats)
        page.keyboard.press('Escape')
        stats.wait_for(state='detached')
        assert page.evaluate('document.documentElement.scrollWidth<=innerWidth+1')
        historical = deepcopy(FIXTURE)
        # Three earlier settled predictions belong to the edition, not to the current draw.
        historical['tournaments'][0]['prediction_summary'].update(
            correct=6, evaluated=7, recorded=9, rate=6/7,
        )
        render(page, historical)
        assert summary.locator('.bracket-summary-sample').inner_text() == '6 správnych zo 7'
        assert normalized_text(summary.locator('.bracket-summary-rate')) == '85,7 %'
        check_no_errors(errors, network)
        return {'width': width, 'frozen_records': 6, 'correct': 3, 'evaluated': 4,
                'accuracy': .75, 'excluded': 1, 'pending': 1, 'without_prediction': 1,
                'current_analysis_does_not_backfill': True}
    finally:
        context.close()


def pending_and_zero_sample_case(browser, out):
    context, page, errors, network = page_for(browser, 320)
    try:
        fixture = deepcopy(FIXTURE)
        tournament = fixture['tournaments'][0]
        first = tournament['draws'][0]['rounds'][0]['matches'][0]
        first['prediction'].update(outcome='pending', outcome_reason='awaiting_start_evidence')
        tournament['prediction_summary'].update(correct=2, evaluated=3, pending=2, rate=2 / 3)
        tournament['tournament_stats'] = []
        render(page, fixture)
        waiting = slot_for(page, 'qf1').locator('.bracket-forecast-state')
        assert waiting.inner_text() == 'Čaká na overenie'
        assert 'chýba potvrdenie' in waiting.get_attribute('title')
        assert slot_for(page, 'final').get_by_text('Čaká na výsledok', exact=True).is_visible()
        assert normalized_text(page.locator('.bracket-summary-rate')) == '66,7 %'
        assert page.locator('.bracket-summary-sample').inner_text() == '2 správne z 3'

        # A frozen timestamp alone is not evidence of durable pre-match storage.
        first['prediction'].pop('first_persisted_at')
        first['prediction']['outcome_reason'] = 'awaiting_persistence_evidence'
        render(page, fixture)
        waiting = slot_for(page, 'qf1').locator('.bracket-forecast-state')
        assert waiting.inner_text() == 'Čaká na overenie'
        assert 'overený čas prvého uloženia' in waiting.get_attribute('title')
        assert page.locator('.bracket-summary-sample').inner_text() == '2 správne z 3'
        slot_for(page, 'qf1').locator('button.bracket-match').click()
        panel = page.get_by_role('dialog', name='Predikcia', exact=True)
        saved = panel.locator('.bracket-forecast-details')
        assert_prediction_times(saved, '2026-11-27T08:05:00.000Z')
        assert 'overený čas prvého uloženia' in saved.locator('.bracket-forecast-state').get_attribute('title')
        page.keyboard.press('Escape')
        panel.wait_for(state='detached')

        # Even an earlier freeze cannot make a post-start storage receipt eligible.
        # The backend owns this settlement; the browser presents its outcome.
        first['prediction'].update(
            outcome='excluded', outcome_reason='late_publication',
            first_persisted_at='2026-11-27T10:01:00+00:00')
        tournament['prediction_summary'].update(pending=1, excluded=2)
        render(page, fixture)
        excluded = slot_for(page, 'qf1').locator('.bracket-forecast-state')
        assert excluded.inner_text() == 'Nezapočítané'
        assert 'trvalo uložená až po začiatku' in excluded.get_attribute('title')
        assert normalized_text(page.locator('.bracket-summary-rate')) == '66,7 %'
        assert page.locator('.bracket-summary-sample').inner_text() == '2 správne z 3'
        assert page.locator('.bracket-summary-count.bracket-outcome-excluded dd').inner_text() == '2'
        slot_for(page, 'qf1').locator('button.bracket-match').click()
        panel = page.get_by_role('dialog', name='Predikcia', exact=True)
        saved = panel.locator('.bracket-forecast-details')
        assert_prediction_times(saved, '2026-11-27T08:05:00.000Z', '2026-11-27T10:01:00.000Z')
        assert 'Predikcia bola trvalo uložená až po začiatku' in saved.locator('.bracket-forecast-state').get_attribute('title')
        page.keyboard.press('Escape')
        panel.wait_for(state='detached')

        for draw in tournament['draws']:
            for round_ in draw['rounds']:
                for match in round_['matches']:
                    match.pop('prediction', None)
        tournament['prediction_summary'] = {
            'correct': 0, 'incorrect': 0, 'evaluated': 0, 'pending': 0,
            'excluded': 0, 'recorded': 0, 'without_prediction': 7, 'rate': None,
            'first_frozen_at': None, 'last_frozen_at': None,
        }
        render(page, fixture)
        assert page.locator('.bracket-summary-rate').inner_text() == '—'
        assert page.get_by_text('Zatiaľ bez vyhodnotených predikcií', exact=True).is_visible()
        assert page.get_by_text('Bez predikcie: 7', exact=True).is_visible()
        assert page.locator('.bracket-match-slot .bracket-forecast-empty').count() == 7
        assert page.locator('.bracket-match-slot .bracket-forecast-probability').count() == 0
        tournament['tournament_stats'] = [
            {'id': 'rounds', 'title': 'Podľa kôl', 'round_counts_version': 1, 'items': []},
        ]
        render(page, fixture)
        page.get_by_role('button', name='Štatistiky turnaja').click()
        stats = page.get_by_role('dialog', name='Štatistiky turnaja')
        assert stats.get_by_text('Zatiaľ bez záznamov podľa kôl.', exact=True).is_visible()
        assert page.evaluate('window.compareCalls') == 0
        check_no_errors(errors, network)
        return {'verification_pending_distinct': True, 'missing_persistence_pending': True,
                'late_publication_excluded': True, 'zero_sample_accuracy': None,
                'missing_predictions': 7, 'retroactive_comparator_calls': 0}
    finally:
        context.close()


def dialogs_case(browser, width, out):
    context, page, errors, network = page_for(browser, width)
    try:
        render(page)
        first = page.locator('button.bracket-match').first
        first.click()
        panel = page.get_by_role('dialog', name='Predikcia', exact=True)
        panel.wait_for(state='visible')
        assert panel.get_by_text('Jannik Sinner', exact=True).count() >= 1
        assert panel.locator('h2').inner_text() == 'Predikcia'
        assert panel.locator('.bracket-current-analysis h3').is_visible()
        saved = panel.locator('.bracket-forecast-details')
        assert normalized_text(saved.locator('.bracket-forecast-probability')) == '72,4 %'
        assert_prediction_times(saved)
        assert saved.get_by_text('✓ Správna', exact=True).is_visible()
        box = panel.bounding_box()
        assert box['x'] >= 0 and box['x'] + box['width'] <= width + 1
        assert panel.evaluate('node=>node.scrollWidth<=node.clientWidth+1')
        page.keyboard.press('Escape')
        panel.wait_for(state='detached')
        assert first.evaluate('node=>document.activeElement===node')
        action = page.locator('.bracket-match-slot .bracket-analysis-action').first
        action.click()
        analysis = page.get_by_role('dialog', name='Predikcia', exact=True)
        analysis.get_by_text('Testovacia analýza', exact=True).wait_for(state='visible')
        assert page.evaluate('window.compareCalls') == 2
        assert analysis.evaluate('node=>node.scrollWidth<=node.clientWidth+1')
        box = analysis.bounding_box()
        assert box['x'] >= 0 and box['x'] + box['width'] <= width + 1
        assert box['y'] >= 0 and box['y'] + box['height'] <= 1001
        page.keyboard.press('Escape')
        analysis.wait_for(state='detached')
        assert action.evaluate('node=>document.activeElement===node')
        check_no_errors(errors, network)
        return {"width": width, "analysis_calls": 2, "focus_return": True,
                "saved_probability": .724, "frozen_at": '2026-11-27T08:05:00.000Z',
                "first_persisted_at": '2026-11-27T08:06:00.000Z',
                "model_version": 'demo-7.2.1'}
    finally:
        context.close()


def automatic_analysis_fallback_case(browser, out):
    context, page, errors, network = page_for(browser, 390, skin=True)
    try:
        fixture = deepcopy(FIXTURE)
        first = fixture['tournaments'][0]['draws'][0]['rounds'][0]['matches'][0]
        first['analysis_context'].update(tour='wta', surface='', best_of=5)
        render(page, fixture)
        card = slot_for(page, 'qf1').locator('button.bracket-match')
        card.click()
        dialog = page.get_by_role('dialog', name='Predikcia', exact=True)
        assert dialog.get_by_text('Doplňte: povrch, formát zápasu.', exact=True).is_visible()
        assert page.evaluate('window.compareCalls') == 0, 'Missing surface or unsupported format must never be guessed'
        assert dialog.locator('details.bracket-analysis-inputs[open]').is_visible()
        fields = dialog.locator('.bracket-analysis-fields').first
        fields.locator('select').nth(1).select_option('clay')
        fields.locator('select').nth(2).select_option('3')
        page.evaluate("""() => {
          window.comparison.load = (...args) => {
            window.compareCalls++;
            window.analysisArgs = args;
            return new Promise((resolve, reject) => {
              window.completeAnalysis = resolve;
              window.failAnalysis = reject;
            });
          };
        }""")
        dialog.get_by_role('button', name='Aktualizovať', exact=True).click()
        assert dialog.get_by_text('Načítavam…', exact=True).is_visible()
        assert dialog.locator('.bracket-preview-skeleton').is_visible()
        page.evaluate("document.querySelector('dialog .bracket-analysis-form').requestSubmit()")
        assert page.evaluate('window.compareCalls') == 1, 'A busy dialog submits exactly once'
        assert page.evaluate('window.analysisArgs.slice(2)') == ['wta', 'clay', 3, '9001']
        page.evaluate("window.failAnalysis(new Error('offline fixture failed'))")
        assert dialog.get_by_text('Analýzu sa nepodarilo načítať.', exact=True).is_visible()
        assert dialog.locator('.bracket-preview-skeleton').is_hidden()
        dialog.get_by_role('button', name='Aktualizovať', exact=True).click()
        page.evaluate("window.completeAnalysis({message:'Po opakovaní načítané'})")
        assert dialog.get_by_text('Po opakovaní načítané', exact=True).is_visible()
        assert page.evaluate('window.compareCalls') == 2
        page.keyboard.press('Escape')
        dialog.wait_for(state='detached')

        # A delayed comparison must not come back after entitlement is removed.
        page.evaluate("""() => {
          window.fixture.tournaments[0].draws[0].rounds[0].matches[0].analysis_context =
            {tour:'atp',surface:'hard',best_of:3};
          return window.openBracket();
        }""")
        card.click()
        assert dialog.locator('.bracket-preview-skeleton').is_visible()
        page.evaluate('window.fixture.analysis_allowed=false; window.openBracket()')
        page.locator('dialog.bracket-match-panel').wait_for(state='detached')
        page.evaluate("window.completeAnalysis({message:'Oneskorená odpoveď'})")
        assert page.get_by_text('Oneskorená odpoveď', exact=True).count() == 0
        card.click()
        assert page.get_by_role('dialog', name='Zápas', exact=True).is_visible()
        assert page.locator('.bracket-current-analysis').count() == 0
        assert page.evaluate('window.compareCalls') == 3
        page.keyboard.press('Escape')
        page.evaluate("""() => {
          window.fixture.analysis_allowed=true;
          window.identityArgs = [];
          window.comparison.load = async (left,right) => {
            window.identityArgs.push([left,right]);
            if (left.player_id) throw {status:404};
            return {message:'Identita overená menom'};
          };
          return window.openBracket();
        }""")
        card.click()
        dialog.get_by_text('Identita overená menom', exact=True).wait_for(state='visible')
        assert page.evaluate('window.identityArgs.map(pair => pair.map(player => player.player_id))') == [
            ['101', '102'], ['', ''],
        ]
        detail = dialog.get_by_role('button', name='Detail zápasu', exact=True)
        detail.click()
        page.locator('dialog.bracket-match-panel').wait_for(state='detached')
        assert page.evaluate('window.detailCalls') == 1
        check_no_errors(errors, network)
        return {'unknown_inputs_not_guessed': True, 'loading_feedback': True, 'retry_works': True,
                'revoked_delayed_analysis_discarded': True}
    finally:
        context.close()


def app_entry_case(browser, width, out, scenario='strict'):
    fixture = deepcopy(FIXTURE)
    tournament = fixture['tournaments'][0]
    rounds = tournament['draws'][0]['rounds']
    match = rounds[0]['matches'][0]
    expected_context = {'tour': 'atp', 'surface': 'hard', 'best_of': 3}
    round_name = 'Štvrťfinále'
    if scenario in ('current', 'current-priority'):
        # Finished historical match: no saved prediction, but the backend has
        # current comparison inputs bound to this exact edition/event/pair.
        match = rounds[1]['matches'][1]
        round_name = 'Semifinále'
        match.pop('analysis_context', None)
        expected_context['surface'] = 'clay'
        match['current_analysis_context'] = {
            **expected_context, 'event_id': match['event_id'],
            'edition_id': tournament['id'],
            'player_ids': sorted(player['id'] for player in match['players']),
            'best_of_source': 'structured_finished_score',
            'source': 'normalized_provider_event',
        }
        if scenario == 'current-priority':
            # A legacy tournament-wide BO5 guess cannot override the exact
            # match context (for example a BO3 qualifying match).
            match['analysis_context'] = {**expected_context, 'best_of': 5}
    elif scenario == 'frozen':
        # Upcoming match: a valid saved record can supply its original scope
        # when no current comparison inputs are available.
        match = rounds[2]['matches'][0]
        round_name = 'Finále'
        match.pop('analysis_context', None)
        expected_context['surface'] = 'clay'
        match['prediction']['edition_id'] = tournament['id']
        match['prediction']['forecast_context'] = dict(expected_context)
    else:
        assert scenario == 'strict', scenario
    original_prediction = deepcopy(match.get('prediction'))
    context = browser.new_context(viewport={'width': width, 'height': 950}, reduced_motion='reduce')
    errors = []
    def route_request(route):
        parsed = urlparse(route.request.url)
        if parsed.netloc != urlparse(ORIGIN).netloc:
            return route.fulfill(status=403, body='External requests disabled in bracket QA')
        if parsed.path == '/app.js':
            source = (WEB / 'app.js').read_text()
            mark = '  boot();'
            assert source.count(mark) == 1
            source = source.replace(mark, '  window.bracketTest={state,setRoute};\n' + mark)
            return route.fulfill(content_type='application/javascript', body=source)
        return static_route(route)
    context.route('**/*', route_request)
    page = context.new_page()
    page.on('pageerror', lambda error: errors.append(str(error)))
    try:
        page.goto(ORIGIN + '/index.html?lang=sk', wait_until='networkidle')
        page.wait_for_function('window.bracketTest && bracketTest.state.ui')
        page.evaluate("""fixture => {
          window.routeFixture = fixture;
          window.BlinqAuth.tournamentBrackets = async () => {
            window.routeRequests++;
            return structuredClone(fixture);
          };
          window.BlinqAuth.comparatorCompare = async (pair, scope) => {
            window.comparatorRequests.push({pair, scope});
            const match = fixture.tournaments.flatMap(t => t.draws)
              .flatMap(d => d.rounds).flatMap(r => r.matches)
              .find(m => m.event_id === pair.event_id);
            return {player1:{name:match.players[0].name,probability:.62},
                    player2:{name:match.players[1].name,probability:.38}};
          };
          window.routeRequests = 0;
          window.comparatorRequests = [];
          bracketTest.state.feed.account = {plan:'legend', status:'active'};
          bracketTest.state.feed.upcoming = [];
          bracketTest.state.feed.board_upcoming = [];
          bracketTest.state.feed.daily_picks = [];
          bracketTest.state.ui.dashboard.bracket_analysis = {plans:{legend:true}};
          document.querySelectorAll('dialog[open]').forEach(dialog => dialog.close());
          document.getElementById('bootSplash')?.remove();
          document.getElementById('cookieConsent')?.remove();
          document.getElementById('appShell').hidden = false;
          bracketTest.setRoute('predictions');
        }""", fixture)
        assert page.evaluate('window.routeRequests') == 0
        if width <= 600:
            page.locator('#mobileTabs #bqm-more').click()
            page.get_by_role('button', name='Pavúk turnaja', exact=True).click()
        else:
            page.locator('.reference-navigation [data-route=bracket]').click()
        assert page.evaluate('location.hash') == '#bracket'
        slot = slot_for(page, match['id'])
        card = slot.locator('button.bracket-match')
        card.wait_for(state='visible')
        assert page.evaluate('window.routeRequests') == 1
        assert page.evaluate('window.comparatorRequests.length') == 0
        assert normalized_text(page.locator('.bracket-summary-rate')) == '75,0 %'
        if scenario == 'strict':
            assert page.get_by_role('heading', name='Pavúk turnaja', exact=True).count() == 1
            assert page.get_by_role('tab', name=tournament['name'], exact=True).count() == 1
            assert page.get_by_role('heading', name=tournament['name'], exact=True).count() == 0
            summary = page.locator('.bracket-prediction-summary')
            assert summary.locator('.bracket-summary-label').inner_text() == 'Úspešnosť predikcií'
            assert summary.locator('.bracket-summary-sample').inner_text() == '3 správne zo 4'
            assert page.locator('.bracket-round-toolbar + .bracket-viewport').count() == 1
            legend = page.locator('.bracket-round-toolbar .bracket-round-nav + .bracket-legend')
            assert legend.inner_text() == 'Víťaz zápasu'
            round_nav = page.locator('.bracket-round-nav').bounding_box()
            assert legend.bounding_box()['y'] < round_nav['y'] + round_nav['height'], 'Legend stays inline at app-entry sizes'
            assert page.locator('.bracket-partial').count() == 0
            if width <= 600:
                assert summary.locator('.bracket-stats-trigger').bounding_box()['height'] >= 44
            stats_button = page.get_by_role('button', name='Štatistiky turnaja')
            assert stats_button.inner_text() == 'Podľa kôl'
            stats_button.click()
            stats = page.get_by_role('dialog', name='Štatistiky turnaja')
            stats.wait_for(state='visible')
            assert stats.locator('h3').first.inner_text() == 'Podľa kôl'
            rows = stats.locator('.bracket-round-stats')
            assert rows.locator('dt').all_text_contents() == ['Štvrťfinále', 'Semifinále', 'Finále']
            assert rows.get_by_text('2 z 3 vyhodnotených', exact=True).is_visible()
            assert rows.get_by_text('Čaká: 0 · Nezapočítané: 1', exact=True).is_visible()
            assert rows.get_by_text('Zatiaľ bez vyhodnotených predikcií', exact=True).is_visible()
            assert rows.get_by_text('Čaká: 1 · Nezapočítané: 0', exact=True).is_visible()
            assert '0 z 0' not in rows.inner_text()
            assert stats.evaluate('node => node.scrollWidth <= node.clientWidth + 1')
            assert page.evaluate('window.routeRequests') == 1
            assert page.evaluate('window.comparatorRequests.length') == 0
            page.screenshot(path=str(out / f'bracket-app-{width}-round-stats.png'))
            page.keyboard.press('Escape')
            stats.wait_for(state='detached')
            assert stats_button.evaluate('node => document.activeElement === node')
        if width <= 600 and scenario != 'strict':
            page.locator('.bracket-round-nav').get_by_role('button', name=round_name, exact=True).click()
            page.wait_for_function("document.querySelector('.bracket-viewport').scrollLeft > 100")
        footer = None
        if original_prediction is None:
            assert slot.get_by_text('Bez predikcie', exact=True).is_visible()
            footer = slot.evaluate('''node => {
                const empty = node.querySelector('.bracket-forecast-empty').getBoundingClientRect();
                const actions = node.querySelector('.bracket-match-actions').getBoundingClientRect();
                const button = node.querySelector('.bracket-analysis-action').getBoundingClientRect();
                return {emptyY:empty.y, actionsY:actions.y, emptyHeight:empty.height,
                        actionsHeight:actions.height, buttonHeight:button.height};
            }''')
            assert abs(footer['emptyY'] - footer['actionsY']) <= 1, footer
            assert abs(footer['emptyHeight'] - footer['actionsHeight']) <= 1, footer
            assert footer['buttonHeight'] >= (44 if width <= 600 else 34), footer
        else:
            assert slot.locator('.bracket-forecast-label').inner_text() == 'Predikcia'
        page.screenshot(path=str(out / f'bracket-app-{width}-{scenario}-cards.png'), full_page=True)
        card.click()
        found = page.get_by_role('dialog', name='Predikcia', exact=True)
        found.locator('.bracket-comparison-preview').wait_for(state='visible')
        assert found.locator('details.bracket-analysis-inputs[open]').count() == 0
        assert not found.locator('details.bracket-comparison-details').get_attribute('open')
        if original_prediction is None:
            assert found.get_by_text('Bez predikcie', exact=True).is_visible()
            assert found.locator('.bracket-forecast-recorded').count() == 0
        else:
            expected_probability = f"{original_prediction['probability'] * 100:.1f}".replace('.', ',') + ' %'
            assert normalized_text(found.locator('.bracket-forecast-probability')) == expected_probability
        summary_heights = found.locator('summary').evaluate_all('nodes=>nodes.map(node=>node.getBoundingClientRect().height)')
        assert all(height >= 44 for height in summary_heights), summary_heights
        page.screenshot(path=str(out / f'bracket-app-{width}-{scenario}-prediction.png'))
        found.get_by_text('Podrobnosti analýzy', exact=True).click()
        found.locator('.bracket-comparison > section').wait_for(state='visible')
        assert normalized_text(found.locator('.bracket-preview-probability').first) == '62,0 %'
        requests = page.evaluate('window.comparatorRequests')
        assert requests == [{
            'pair': {**expected_context, 'event_id': match['event_id'],
                     'player1_id': match['players'][0]['id'], 'player2_id': match['players'][1]['id']},
            'scope': 'bracket',
        }], requests
        assert page.evaluate('document.documentElement.scrollWidth <= innerWidth + 1')
        assert not errors, errors
        page.screenshot(path=str(out / f'bracket-app-{width}-{scenario}-details.png'))
        page.keyboard.press('Escape')
        found.wait_for(state='detached')
        assert card.evaluate('node=>document.activeElement===node')
        assert normalized_text(page.locator('.bracket-summary-rate')) == '75,0 %'
        assert page.locator('.bracket-summary-sample').inner_text() == '3 správne zo 4'
        if original_prediction is None:
            assert slot.get_by_text('Bez predikcie', exact=True).is_visible()
            assert slot.locator('.bracket-forecast-probability').count() == 0
        else:
            assert normalized_text(slot.locator('.bracket-forecast-probability')) == expected_probability
        assert page.evaluate('window.routeFixture') == fixture, 'A current analysis must not mutate the saved feed'
        return {'width': width, 'scenario': scenario, 'route_clicks': 1, 'comparison_requests': 1,
                'automatic_render': True, 'saved_accuracy': .75, 'saved_record_unchanged': True,
                'footer': footer, 'summary_targets_px': summary_heights}
    finally:
        context.close()


def context_boundaries_case(browser, out):
    context, page, errors, network = page_for(browser, 390, skin=True)
    try:
        cases = [
            ('unknown', {}, None, None),
            ('incomplete-current', {}, {'surface': ''}, None),
            ('invalid-wta-format', {}, {'tour': 'wta', 'best_of': 5}, None),
            ('wrong-current-event', {}, {'event_id': '9002'}, None),
            ('wrong-current-edition', {}, {'edition_id': 'other-edition'}, None),
            ('wrong-current-pair', {}, {'player_ids': ['101', '999']}, None),
            ('frozen-known-tour-conflict', {'tour': 'wta'}, None, {}),
            ('wrong-frozen-edition', {}, None, {'edition_id': 'other-edition'}),
            ('wrong-frozen-event', {}, None, {'event_id': '9002'}),
            ('wrong-frozen-pair', {}, None, {'player_ids': ['101', '999']}),
            ('invalid-frozen-format', {}, None, {'forecast_context': {'tour': 'wta', 'surface': 'hard', 'best_of': 5}}),
            ('partial-records-not-merged', {}, {'surface': '', 'best_of': None},
             {'forecast_context': {'surface': 'hard', 'best_of': 3}}),
        ]
        for name, known, current_changes, frozen_changes in cases:
            fixture = deepcopy(FIXTURE)
            tournament = fixture['tournaments'][0]
            match = tournament['draws'][0]['rounds'][0]['matches'][0]
            match['analysis_context'] = known
            if current_changes is not None:
                match['current_analysis_context'] = {
                    'event_id': match['event_id'], 'edition_id': tournament['id'],
                    'player_ids': ['101', '102'], 'tour': 'atp', 'surface': 'hard', 'best_of': 3,
                    'source': 'normalized_provider_event', **current_changes,
                }
            if frozen_changes is not None:
                match['prediction'].update(
                    edition_id=tournament['id'],
                    forecast_context={'tour': 'atp', 'surface': 'hard', 'best_of': 3})
                match['prediction'].update(frozen_changes)
            render(page, fixture)
            slot_for(page, 'qf1').locator('button.bracket-match').click()
            dialog = page.get_by_role('dialog', name='Predikcia', exact=True)
            assert dialog.locator('details.bracket-analysis-inputs[open]').is_visible(), name
            assert dialog.locator('.bracket-analysis-fields').first.is_visible(), name
            assert page.evaluate('window.compareCalls') == 0, name
            assert dialog.locator('.bracket-preview-skeleton').count() == 0, name
            assert page.evaluate('window.fixture') == fixture, name
            if name == 'unknown':
                page.screenshot(path=str(out / 'bracket-context-unknown-390.png'))
            page.keyboard.press('Escape')
            dialog.wait_for(state='detached')
        check_no_errors(errors, network)
        return {'rejected_contexts': [name for name, *_ in cases],
                'comparison_requests': 0, 'fallback_form_visible': True}
    finally:
        context.close()


def access_case(browser, out):
    context, page, errors, network = page_for(browser)
    try:
        fixture = deepcopy(FIXTURE)
        fixture['analysis_allowed'] = False
        # Deliberately retain private fields in this denied test payload: the
        # client must not reveal them even if a stale response includes them.
        render(page, fixture)
        assert page.locator('.bracket-analysis-action').count() == 0
        assert page.locator('.bracket-forecast, .bracket-prediction-summary, .bracket-stats-trigger').count() == 0
        page.locator('button.bracket-match').first.click()
        panel = page.get_by_role('dialog', name='Zápas', exact=True)
        assert panel.locator('.bracket-forecast-details').count() == 0
        assert panel.get_by_text('Predikcia', exact=True).count() == 0
        page.evaluate('window.openBracket()')
        page.keyboard.press('Escape')
        page.locator('dialog.bracket-match-panel').wait_for(state='detached')
        assert page.locator('.bracket-analysis-action').count() == 0, 'Reopening a denied draw must not restore comparison access'
        assert page.locator('.bracket-forecast, .bracket-prediction-summary, .bracket-stats-trigger').count() == 0

        # Statistics follow the same server permission, both when first
        # rendered from a stale payload and when an open dialog is revoked.
        page.evaluate('window.fixture.analysis_allowed=true; window.openBracket()')
        page.get_by_role('button', name='Štatistiky turnaja', exact=True).click()
        stats = page.get_by_role('dialog', name='Štatistiky turnaja', exact=True)
        stats.get_by_text('3 z 4 vyhodnotených', exact=True).wait_for(state='visible')
        page.evaluate('window.fixture.analysis_allowed=false; window.openBracket()')
        page.locator('dialog.bracket-stats-dialog').wait_for(state='detached')
        assert page.locator('.bracket-analysis-action').count() == 0
        assert page.locator('.bracket-forecast, .bracket-prediction-summary, .bracket-stats-trigger').count() == 0
        assert page.evaluate('window.compareCalls') == 0
        check_no_errors(errors, network)
        return {"server_denial_preserved": True, "saved_prediction_hidden": True,
                "revoked_statistics_removed": True, "analysis_calls": 0}
    finally:
        context.close()


def refresh_open_dialog_case(browser, out):
    context, page, errors, network = page_for(browser)
    try:
        render(page)
        page.locator('button.bracket-match').first.click()
        match_panel = page.get_by_role('dialog', name='Predikcia', exact=True)
        page.evaluate("window.fixture.tournaments[0].name='Obnovený žreb'; window.openBracket()")
        assert match_panel.is_visible(), 'A normal data refresh must preserve the open match dialog'
        page.keyboard.press('Escape')
        page.get_by_role('tab', name='Obnovený žreb').wait_for(state='visible')
        page.evaluate("window.staleAnalysisAction=document.querySelector('.bracket-match-slot .bracket-analysis-action')")
        page.locator('.bracket-match-slot .bracket-analysis-action').first.click()
        analysis = page.get_by_role('dialog', name='Predikcia', exact=True)
        analysis.get_by_text('Testovacia analýza', exact=True).wait_for(state='visible')
        page.evaluate("window.fixture.analysis_allowed=false; window.openBracket()")
        # A role locator stops matching as soon as a dialog closes. Inspect
        # the actual DOM so queued close handlers cannot hide a stale form.
        page.locator('dialog.bracket-analysis-panel').wait_for(state='detached')
        assert page.locator('.bracket-analysis-action').count() == 0, 'Refreshed server denial must remove analysis actions immediately'
        assert page.locator('.bracket-forecast, .bracket-prediction-summary, .bracket-stats-trigger').count() == 0
        page.evaluate('window.staleAnalysisAction.click()')
        assert page.locator('dialog.bracket-analysis-panel').count() == 0, 'A stale action must not reopen denied analysis'
        assert page.evaluate('window.compareCalls') >= 1
        check_no_errors(errors, network)
        return {'normal_refresh_deferred': True, 'revoked_analysis_closed': True,
                'stale_analysis_action_blocked': True}
    finally:
        context.close()


def revoke_saved_prediction_case(browser, out):
    context, page, errors, network = page_for(browser, 390)
    try:
        render(page)
        slot_for(page, 'qf1').locator('button.bracket-match').click()
        panel = page.get_by_role('dialog', name='Predikcia', exact=True)
        panel.locator('.bracket-forecast-details').wait_for(state='visible')
        page.evaluate('window.fixture.analysis_allowed=false; window.openBracket()')
        page.locator('dialog.bracket-match-panel').wait_for(state='detached')
        assert page.locator('.bracket-forecast, .bracket-prediction-summary, .bracket-stats-trigger').count() == 0
        assert page.locator('.bracket-match-slot .bracket-analysis-action').count() == 0
        assert page.get_by_role('tabpanel').evaluate('node=>document.activeElement===node')
        # The result itself remains inspectable after access is revoked, while
        # a fresh dialog must not reopen the stale saved prediction.
        slot_for(page, 'qf1').locator('button.bracket-match').click()
        reopened = page.get_by_role('dialog', name='Zápas', exact=True)
        reopened.wait_for(state='visible')
        assert reopened.locator('.bracket-forecast-details').count() == 0
        assert reopened.get_by_role('heading', name='Uložená predikcia', exact=True).count() == 0
        page.keyboard.press('Escape')
        reopened.wait_for(state='detached')
        assert page.evaluate('window.compareCalls') == 1
        check_no_errors(errors, network)
        return {'revoked_saved_prediction_closed': True, 'private_data_removed': True,
                'reopened_result_is_public_only': True, 'focus_return_to_panel': True}
    finally:
        context.close()


def text_and_empty_case(browser, out):
    context, page, errors, network = page_for(browser, 320)
    try:
        fixture = deepcopy(FIXTURE)
        payload = '<img src=x onerror="window.injected=true">'
        fixture['tournaments'][0]['draws'][0]['rounds'][0]['matches'][0]['players'][0]['name'] = payload
        render(page, fixture)
        assert page.locator('.bracket-player').first.inner_text().startswith(payload)
        assert page.locator('.bracket-player img').count() == 0
        assert page.locator('.bracket-forecast-name').first.inner_text() == payload
        assert page.locator('.bracket-forecast-name img').count() == 0
        assert page.evaluate('window.injected === undefined')
        assert page.evaluate('document.documentElement.scrollWidth<=innerWidth+1')
        page.evaluate("window.fixture={schema:1,analysis_allowed:false,tournaments:[]};window.openBracket()")
        assert page.locator('.bracket-status').inner_text() == 'Dnes nie je dostupný žiadny pavúk.'
        assert page.locator('.bracket-round').count() == 0
        fixture = deepcopy(FIXTURE)
        fixture['tournaments'][0]['draws'] = []
        render(page, fixture)
        assert page.get_by_text('Žreb zatiaľ nie je dostupný.', exact=True).is_visible()
        check_no_errors(errors, network)
        return {"escaped_player_text": True, "empty_feed_and_missing_draw": True}
    finally:
        context.close()


def races_and_retry_case(browser, out):
    context, page, errors, network = page_for(browser)
    try:
        page.evaluate(SETUP, deepcopy(FIXTURE))
        page.evaluate("""() => {
          window.pending = [];
          window.BlinqAuth.tournamentBrackets = () => new Promise(resolve => pending.push(resolve));
          window.firstOpen = window.openBracket();
          window.secondOpen = window.openBracket();
          window.pending[1]({...window.fixture,tournaments:[{...window.fixture.tournaments[0],name:'Novší výsledok'}]});
        }""")
        page.get_by_role('tab', name='Novší výsledok').wait_for(state='visible')
        page.evaluate("window.pending[0]({...window.fixture,tournaments:[{...window.fixture.tournaments[0],name:'Starý výsledok'}]})")
        page.evaluate('Promise.all([window.firstOpen,window.secondOpen])')
        assert page.get_by_role('tab', name='Novší výsledok').is_visible()
        assert page.get_by_role('tab', name='Starý výsledok').count() == 0
        page.evaluate("window.BlinqAuth.tournamentBrackets=async()=>{throw new Error('offline fixture failure')}; window.openBracket()")
        retry = page.get_by_role('button', name='Skúsiť znova')
        retry.wait_for(state='visible')
        page.evaluate('window.BlinqAuth.tournamentBrackets=async()=>window.fixture')
        retry.click()
        page.locator('.bracket-round').first.wait_for(state='visible')
        check_no_errors(errors, network)
        return {"stale_response_ignored": True, "retry_recovers": True}
    finally:
        context.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', type=Path, default=Path('/tmp/blinq-bracket-qa'))
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    cases = []
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True, executable_path=browser_path())
        definitions = [(f'layout-{width}', lambda w=width: layout_case(browser, w, args.out)) for width in (1440, 390, 320)]
        definitions += [(f'tournament-strip-{width}', lambda w=width: tournament_strip_case(browser, w))
                        for width in (1276, 390)]
        definitions += [(f'full-skin-{width}', lambda w=width: layout_case(browser, w, args.out, skin=True)) for width in (1440, 390)]
        definitions += [('connections-and-winners', lambda: geometry_case(browser, args.out)),
                        ('partial-draw', lambda: partial_case(browser, args.out)),
                        ('frozen-predictions-desktop', lambda: predictions_case(browser, 1440, args.out)),
                        ('frozen-predictions-mobile', lambda: predictions_case(browser, 320, args.out)),
                        ('pending-and-zero-sample', lambda: pending_and_zero_sample_case(browser, args.out)),
                        ('dialogs-desktop', lambda: dialogs_case(browser, 1440, args.out)),
                        ('dialogs-mobile', lambda: dialogs_case(browser, 320, args.out)),
                        ('auto-analysis-fallback', lambda: automatic_analysis_fallback_case(browser, args.out)),
                        ('context-boundaries', lambda: context_boundaries_case(browser, args.out)),
                        ('app-entry-1440', lambda: app_entry_case(browser, 1440, args.out)),
                        ('app-entry-390', lambda: app_entry_case(browser, 390, args.out)),
                        ('app-current-priority-390', lambda: app_entry_case(browser, 390, args.out, 'current-priority')),
                        ('access-denial', lambda: access_case(browser, args.out)),
                        ('refresh-open-dialog', lambda: refresh_open_dialog_case(browser, args.out)),
                        ('revoke-saved-prediction', lambda: revoke_saved_prediction_case(browser, args.out)),
                        ('escaping-and-empty', lambda: text_and_empty_case(browser, args.out)),
                        ('race-and-retry', lambda: races_and_retry_case(browser, args.out))]
        definitions += [(f'app-{scenario}-{width}', lambda s=scenario, w=width: app_entry_case(browser, w, args.out, s))
                        for scenario in ('current', 'frozen') for width in (1440, 390)]
        try:
            for name, run in definitions:
                try:
                    details = run()
                    cases.append({'name': name, 'result': 'PASS', 'details': details})
                    print(f'PASS {name}', flush=True)
                except Exception as error:
                    cases.append({'name': name, 'result': 'FAIL', 'error': str(error), 'traceback': traceback.format_exc()})
                    print(f'FAIL {name}: {error}', flush=True)
        finally:
            browser.close()
    report = {
        'commit': subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=WEB.parent, text=True).strip(),
        'source_sha256': {name: hashlib.sha256((WEB / name).read_bytes()).hexdigest() for name in ['bracket.js', 'bracket.css']},
        'cases': cases,
        'passed': sum(case['result'] == 'PASS' for case in cases),
        'total': len(cases),
    }
    (args.out / 'results.json').write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n')
    print(json.dumps({'passed': report['passed'], 'total': report['total'], 'report': str(args.out / 'results.json')}))
    return int(report['passed'] != report['total'])


if __name__ == '__main__':
    raise SystemExit(main())
