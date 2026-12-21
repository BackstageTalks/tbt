from datetime import datetime, timezone
import pytest

from tbt.services.market_selection import (
    betting_day_bounds,
    build_selection_candidate_snapshot,
    decimal_odds,
    enrich_current_betting_day_odds,
    extract_match_winner_odds,
    select_market_sections,
)
from tbt.services import market_selection as ms_legacy


@pytest.fixture(autouse=True)
def _legacy_value_rule(monkeypatch):
    """These cases document the pre-2026-12-20 VALUE rule (15 % gap, no cap)."""
    monkeypatch.setattr(ms_legacy, "VALUE_MAX_ODDS_DIFFERENCE", 0.15)
    monkeypatch.setattr(ms_legacy, "VALUE_LIMIT", None)



def row(event_id, probability, odds, opponent_odds, *, depth=.9, surface1=12, surface2=12, matches1=50, matches2=50, rank1=None, rank2=None):
    p1 = probability
    p2 = 1 - probability
    winner = 'p1' if p1 >= p2 else 'p2'
    selected_odds = odds
    market = {
        'player1_odds': selected_odds if winner == 'p1' else opponent_odds,
        'player2_odds': opponent_odds if winner == 'p1' else selected_odds,
    }
    raw1, raw2 = 1 / market['player1_odds'], 1 / market['player2_odds']
    total = raw1 + raw2
    market['player1_implied_probability'] = raw1 / total
    market['player2_implied_probability'] = raw2 / total
    fair = market['player1_implied_probability'] if winner == 'p1' else market['player2_implied_probability']
    model_probability = max(p1, p2)
    return {
        'event_id': event_id,
        'scheduled_at': '2026-09-07T12:00:00+00:00',
        'tour': 'ATP', 'tournament': 'Test', 'surface': 'hard',
        'competition': 'ATP', 'model_version': 'test', 'created_at': '2026-09-07T06:00:00Z',
        'player1': {'id': 'p1', 'name': 'Alpha', 'probability': p1, 'rank': rank1},
        'player2': {'id': 'p2', 'name': 'Beta', 'probability': p2, 'rank': rank2},
        'winner_id': winner,
        'confidence': model_probability,
        'data_depth': depth,
        'quality': {
            'player1': {'matches': matches1, 'surface_matches': surface1},
            'player2': {'matches': matches2, 'surface_matches': surface2},
            'surface_known': True,
        },
        'betting': {
            'market': 'match_winner',
            'selection': 'Alpha' if winner == 'p1' else 'Beta',
            'selection_id': winner,
            'odds': selected_odds,
            'fair_implied_probability': fair,
            'model_probability': model_probability,
            'edge': model_probability - fair,
            'expected_value': model_probability * selected_odds - 1,
            'provider_id': 1,
            'betting_day': '2026-09-07', 'captured_at': '2026-09-07T07:00:00Z',
        },
        'match_winner_market': market,
    }


def test_candidate_snapshot_keeps_selected_and_unselected_without_post_match_fields():
    selected = row('selected-top', .72, 1.60, 2.50, depth=1.0)
    unpriced = row('unpriced', .73, 1.70, 2.30, depth=.95)
    unpriced.pop('betting', None)
    unpriced.pop('match_winner_market', None)
    # Deliberately inject fields that must never enter replay evidence.
    selected['result'] = {'correct': True}
    selected['stats'] = {'p1_aces': 99}
    snap = build_selection_candidate_snapshot(
        [selected, unpriced], generated_at=datetime(2026, 10, 8, 6, 30, tzinfo=timezone.utc)
    )
    assert snap['scope'] == {
        'all_singles_selector_inputs': 2,
        'priced_match_winner_inputs': 1,
        'selected_public_sections': 1,
        'post_match_fields_excluded': True,
    }
    rows = {item['event_id']: item for item in snap['rows']}
    assert rows['selected-top']['selected_section'] == 'top_daily'
    assert rows['selected-top']['selection_tier'] == 'sports_0.60'
    assert rows['unpriced']['priced'] is False
    assert rows['unpriced']['selected_section'] is None
    serialized = str(snap).lower()
    assert 'correct' not in serialized
    assert 'p1_aces' not in serialized


def test_decimal_odds_supports_fractional_and_decimal():
    assert decimal_odds('7/10') == 1.7
    assert decimal_odds(1.85) == 1.85
    assert decimal_odds('0.85') is None


@pytest.mark.parametrize('level', ['envelope', 'market', 'choice'])
@pytest.mark.parametrize('flag', [True, 'true', 'false', None, 0, 1])
def test_unavailable_odds_never_enter_current_market(level, flag):
    payload = {'markets': [{'marketName': 'Full time', 'suspended': False, 'choices': [
        {'name': '1', 'fractionalValue': '4/5', 'suspended': False},
        {'name': '2', 'fractionalValue': '1/1', 'suspended': False},
    ]}]}
    target = {'envelope': payload, 'market': payload['markets'][0],
              'choice': payload['markets'][0]['choices'][0]}[level]
    target['suspended'] = flag
    assert extract_match_winner_odds(payload, 'Alpha', 'Beta') is None


def test_suspended_market_does_not_hide_separate_available_market():
    choices = [{'name': '1', 'fractionalValue': '4/5'},
               {'name': '2', 'fractionalValue': '1/1'}]
    payload = {'markets': [
        {'marketName': 'Full time', 'suspended': True, 'choices': choices},
        {'marketName': 'Full time', 'suspended': False, 'choices': choices},
    ]}
    assert extract_match_winner_odds(payload, 'Alpha', 'Beta')['player1_odds'] == 1.8


@pytest.mark.parametrize('sources,accepted', [
    ((7, 8), False), ((7, None), False), ((None, 7), False),
    ((7, '7'), True), ((0, 0), True), ((None, None), True),
])
def test_two_way_odds_do_not_invent_source_attribution(sources, accepted):
    payload = {'markets': [{'marketName': 'Full time', 'choices': [
        {'name': '1', 'fractionalValue': '4/5', 'sourceId': sources[0]},
        {'name': '2', 'fractionalValue': '1/1', 'sourceId': sources[1]},
    ]}]}
    result = extract_match_winner_odds(payload, 'Alpha', 'Beta')
    assert (result is not None) is accepted
    if accepted:
        assert result['source_id'] == sources[0]
        assert result['source_id_known'] is (sources[0] is not None)


def test_extract_match_winner_odds_from_nested_provider_shape():
    payload = {'markets': [{'marketName': 'Full time', 'choices': [
        {'choiceName': 'Alpha', 'fractionalValue': 1.80, 'initialFractionalValue': 1.75},
        {'choiceName': 'Beta', 'fractionalValue': 2.05, 'initialFractionalValue': 2.10},
    ]}]}
    market = extract_match_winner_odds(payload, 'Alpha', 'Beta')
    assert market is not None
    assert market['player1_odds'] == 1.80
    assert market['player2_odds'] == 2.05
    assert abs(market['player1_implied_probability'] + market['player2_implied_probability'] - 1) < 1e-12


def test_betting_day_uses_six_am_bratislava_boundary():
    now = datetime(2026, 9, 7, 3, 0, tzinfo=timezone.utc)
    start, end, key = betting_day_bounds(now, start_hour=6)
    assert key == '2026-09-06'
    assert start.isoformat() == '2026-09-06T04:00:00+00:00'
    assert end.isoformat() == '2026-09-07T04:00:00+00:00'


def test_retired_top200_cannot_claim_ranked_picks_from_active_sections():
    rows = [
        row('ranked-short', .75, 1.30, 3.40, depth=1.0, rank1=150, rank2=420),
        row('ranked-value', .72, 1.90, 2.00, depth=1.0, rank1=360, rank2=88),
        row('ranked-top', .70, 1.60, 2.50, depth=1.0, rank1=199, rank2=260),
    ]
    sections = select_market_sections(rows)
    assert sections['top200_picks'] == []
    assert [item['event_id'] for item in sections['prime_picks']] == ['ranked-short']
    assert [item['event_id'] for item in sections['value_picks']] == ['ranked-value']
    assert [item['event_id'] for item in sections['top_daily_picks']] == ['ranked-top']
    meta = sections['market_selection']
    assert meta['selection_policy'] == 'sports_tiered_top5_60_v26'
    assert meta['exclusive_assignment']['priority'] == ['value', 'top_daily', 'prime']
    assert 'top200_rule' not in meta



def test_retired_top200_never_steals_from_ranked_three_top():
    rows = [row(f'ranked-{i}', .80 - i*.01, 1.60, 2.50, depth=1.0,
                rank1=100+i, rank2=500) for i in range(7)]
    sections = select_market_sections(rows)
    assert sections['top200_picks'] == []
    assert [x['event_id'] for x in sections['top_daily_picks']] == [
        f'ranked-{i}' for i in range(5)]
    assert sections['market_selection']['selection_counts']['top_daily'] == 5

def test_probability_first_odds_buckets_match_product_policy():
    rows = [
        row('prime', .72, 1.30, 2.70),
        row('top', .76, 1.50, 2.55),
        row('value', .70, 1.90, 2.05),  # symmetric gap ~7.6%, close odds
        row('top-not-value', .74, 1.90, 2.40),  # gap >15%, remains Top
    ]
    sections = select_market_sections(rows)
    assert [x['event_id'] for x in sections['prime_picks']] == ['prime']
    assert [x['event_id'] for x in sections['value_picks']] == ['value']
    assert [x['event_id'] for x in sections['top_daily_picks']] == ['top', 'top-not-value']
    meta = sections['market_selection']
    assert meta['selection_policy'] == 'sports_tiered_top5_60_v26'
    assert meta['value_rule']['assignment_priority'] == 1
    assert meta['value_rule']['max_two_way_odds_difference'] == .15
    assert meta['top_daily_rule']['value_priority_exclusion'] is True



def test_top60_value60_floors_apply_when_overrides_try_to_lower_them():
    rows = [
        row('p599-prime', .599, 1.40, 3.10, depth=1.0),
        row('p599-top', .599, 1.70, 2.20, depth=1.0),
        row('v599', .599, 1.90, 2.00, depth=1.0),
        row('v600', .60, 1.90, 2.00, depth=1.0),
        row('v650', .65, 1.90, 2.00, depth=1.0),
        row('p600', .60, 1.60, 2.30, depth=1.0),
    ]
    sections = select_market_sections(rows, prime_min_probability=.50,
                                     top_min_probability=.50, value_min_probability=.50)
    assert [x['event_id'] for x in sections['value_picks']] == ['v650', 'v600']
    assert {x['event_id'] for x in sections['top_daily_picks']} == {'p600'}
    assert sections['prime_picks'] == []
    assert sections['market_selection']['selection_counts']['top_daily_shortfall'] == 2
    assert all(x['odds'] >= 1.50 for x in sections['top_daily_picks'])


def test_champion_depth_050_accepts_acca_top_and_value_with_surface_and_price_gates():
    # Changing the eligibility floor does not retrain the model or remove its
    # existing count-based probability adjustment.
    acca = row('acca-050', .90, 1.30, 3.20, depth=.50, surface1=5, surface2=5)
    top = row('top-050', .90, 1.60, 2.60, depth=.50, surface1=5, surface2=5)
    value = row('value-050', .90, 1.90, 1.95, depth=.50, surface1=5, surface2=5)
    too_shallow = row('top-029', .90, 1.60, 2.60, depth=.29, surface1=5, surface2=5)
    no_surface = row('top-no-surface', .90, 1.60, 2.60, depth=.50, surface1=4, surface2=5)
    low_odds = row('low-odds', .90, 1.49, 2.60, depth=.50, surface1=5, surface2=5)
    before = [acca, top, value, too_shallow, no_surface, low_odds]
    from copy import deepcopy
    original = deepcopy(before)
    result = select_market_sections(before)
    assert {x['event_id'] for x in result['prime_picks']} == {'acca-050', 'low-odds'}
    assert [x['event_id'] for x in result['top_daily_picks']] == ['top-050']
    assert [x['event_id'] for x in result['value_picks']] == ['value-050']
    assert result['market_selection']['top_rejection_counts']['insufficient_data_depth'] >= 1
    assert result['market_selection']['top_rejection_counts']['insufficient_surface_history'] >= 1
    assert before == original
    assert result['market_selection']['prime_rule']['min_data_depth'] == .50
    assert result['market_selection']['top_daily_rule']['min_data_depth'] == .30
    assert result['market_selection']['value_rule']['min_data_depth'] == .50


def test_top_depth_030_reaches_quote_requests_without_relaxing_value_or_acca():
    provider = _OddsProvider()
    rows = [
        row('quote-050', .90, 1.60, 2.60, depth=.50, surface1=5, surface2=5),
        row('quote-049', .90, 1.60, 2.60, depth=.49, surface1=5, surface2=5),
        row('quote-030', .90, 1.60, 2.60, depth=.30, surface1=5, surface2=5),
        row('quote-029', .90, 1.60, 2.60, depth=.29, surface1=5, surface2=5),
    ]
    for item in rows:
        item.pop('betting', None)
        item.pop('match_winner_market', None)
    _, report = enrich_current_betting_day_odds(
        provider, rows, now=datetime(2026, 9, 7, 8, tzinfo=timezone.utc))
    assert provider.called == [('quote-050', 1), ('quote-049', 1), ('quote-030', 1)]
    assert report['candidate_gate']['min_data_depth'] == .50
    assert report['candidate_gate']['top_only_lane']['min_data_depth'] == .30
    assert report['provider_call_attempts'] == 3
    assert report['candidate_gate']['min_surface_matches_each'] == 3


def test_blinq_probability_shrinks_raw_confidence_by_data_depth():
    shallow = row('shallow90', .90, 1.90, 2.00, depth=.30, surface1=20, surface2=20)
    deep = row('deep90', .90, 1.90, 2.00, depth=1.0, surface1=20, surface2=20)
    sections = select_market_sections([shallow, deep])
    assert [x['event_id'] for x in sections['value_picks']] == ['deep90']
    assert abs(sections['value_picks'][0]['probability'] - .90) < 1e-12

def test_low_data_depth_cannot_publish_high_probability_pick():
    rows = [
        row('fake90', .90, 1.40, 3.20, depth=.30, surface1=20, surface2=20),
        row('deep70', .70, 1.45, 3.20, depth=.90, surface1=20, surface2=20),
    ]
    sections = select_market_sections(rows)
    assert sections['top_daily_picks'] == []
    assert [x['event_id'] for x in sections['prime_picks']] == ['deep70']


def test_surface_depth_fails_closed():
    rows = [
        row('poor-surface-prime', .90, 1.40, 3.00, depth=1.0, surface1=4, surface2=20),
        row('poor-surface-value', .90, 1.90, 2.00, depth=1.0, surface1=2, surface2=20),
    ]
    sections = select_market_sections(rows)
    assert sections['prime_picks'] == []
    assert sections['value_picks'] == []


def test_value_has_priority_over_top_when_both_qualify():
    sections = select_market_sections([row('both', .80, 1.90, 2.00, depth=.95, surface1=20, surface2=20)])
    assert [x['event_id'] for x in sections['value_picks']] == ['both']
    assert sections['top_daily_picks'] == []
    assert sections['market_selection']['exclusive_assignment']['priority'][:2] == ['value', 'top_daily']




def test_top_ranks_all_four_valid_choices_not_first_arbitrary_confidence_tier():
    rows = [row(f'core{i}', .80+i*.01, 1.60+i*.01, 2.60, depth=1.0)
            for i in range(3)]
    rows.append(row('another-eligible', .75, 1.70, 2.50, depth=1.0))
    sections = select_market_sections(rows, top_limit=None)
    assert {x['event_id'] for x in sections['top_daily_picks']} == {
        'core0','core1','core2','another-eligible'}
    assert len(sections['top_daily_picks']) == 4
    assert sections['market_selection']['selection_counts']['top_fallback_added'] == 0

def test_odds_150_belongs_to_top_not_prime():
    sections = select_market_sections([row('boundary', .72, 1.50, 2.60, depth=1.0)])
    assert sections['prime_picks'] == []
    assert [x['event_id'] for x in sections['top_daily_picks']] == ['boundary']

def test_value_close_odds_uses_symmetric_15_percent_rule():
    close = row('close', .70, 1.81, 2.05, depth=1.0)   # 12.99%
    far = row('far', .70, 1.81, 2.15, depth=1.0)      # 17.72%
    sections = select_market_sections([close, far])
    assert [x['event_id'] for x in sections['value_picks']] == ['close']
    assert [x['event_id'] for x in sections['top_daily_picks']] == ['far']


def test_ev_and_edge_do_not_control_publication():
    # Short price has negative EV under the model but still qualifies for Prime;
    # this is intentional because publication is probability+evidence+odds bucket.
    item = row('negative-ev-prime', .70, 1.20, 5.50, depth=.95, surface1=20, surface2=20)
    assert item['betting']['expected_value'] < 0
    sections = select_market_sections([item])
    assert [x['event_id'] for x in sections['prime_picks']] == ['negative-ev-prime']


def test_sections_remain_mutually_exclusive():
    rows = [row(f'e{i}', .70 + i*.01, 1.85 + i*.01, 1.95 + i*.01) for i in range(5)]
    sections = select_market_sections(rows)
    all_rows = sections['top200_picks'] + sections['prime_picks'] + sections['top_daily_picks'] + sections['value_picks']
    identities = {(x['event_id'], x['betting']['selection_id']) for x in all_rows}
    assert len(all_rows) == len(identities)


class _OddsProvider:
    def __init__(self): self.called = []
    def event_odds(self, event_id, provider_id=1):
        self.called.append((event_id, provider_id))
        return {'markets': [{'marketName': 'Full time', 'choices': [
            {'choiceName': 'Alpha', 'fractionalValue': 1.55},
            {'choiceName': 'Beta', 'fractionalValue': 2.45},
        ]}]}


def test_exhausted_budget_stops_outbound_attempts_but_still_uses_later_cached_quotes():
    from tbt.providers.budget import RequestBudgetExceeded

    class Exhausted:
        def __init__(self): self.called = []
        def event_odds(self, event_id, provider_id=1):
            self.called.append(event_id)
            raise RequestBudgetExceeded('exhausted')

    provider = Exhausted()
    rows = [row('first', .80, 1.8, 2.0), row('skip', .75, 1.8, 2.0), row('cached', .70, 1.8, 2.0)]
    cached = {'cached': _OddsProvider().event_odds('cached')}
    enriched, report = enrich_current_betting_day_odds(provider, rows, now=datetime(2026,9,7,8,tzinfo=timezone.utc), prefetched_payloads=cached)
    assert provider.called == ['first']
    assert report['stopped_on_budget'] is True
    assert report['skipped_budget'] == 2
    assert report['errors'] == 0
    assert report['odds_available'] == 1
    assert report['cache_hits'] == 1
    assert report['provider_call_attempts'] == 1


def test_odds_errors_are_classified_without_publishing_exception_body():
    class Broken:
        def event_odds(self, event_id, provider_id=1):
            raise RuntimeError('RapidAPI HTTP 404 for endpoint: private response text')

    _, report = enrich_current_betting_day_odds(Broken(), [row('first', .80, 1.8, 2.0)], now=datetime(2026,9,7,8,tzinfo=timezone.utc))
    assert report['error_types'] == {'http_404': 1}
    assert 'private response' not in str(report)


def test_morning_odds_discovery_prices_top60_depth30_candidates_with_existing_budget():
    provider = _OddsProvider()
    rows = [
        row('eligible', .70, 1.60, 2.20, depth=.80, surface1=5, surface2=5),
        row('top60', .63, 1.60, 2.20, depth=.80, surface1=5, surface2=5),
        row('weak', .59, 1.60, 2.20, depth=1.0, surface1=20, surface2=20),
        row('shallow', .80, 1.60, 2.20, depth=.49, surface1=20, surface2=20),
        row('surface', .80, 1.60, 2.20, depth=1.0, surface1=2, surface2=20),
    ]
    for item in rows:
        item.pop('betting', None); item.pop('match_winner_market', None)
    enriched, report = enrich_current_betting_day_odds(
        provider, rows, now=datetime(2026,9,7,8,0,tzinfo=timezone.utc))
    assert provider.called == [('eligible', 1), ('shallow', 1), ('top60', 1)]
    assert report['candidate_gate']['min_probability'] == .60
    assert report['candidate_gate']['min_data_depth'] == .50
    assert report['candidate_gate']['top_only_lane']['min_data_depth'] == .30
    assert report['candidate_gate']['min_surface_matches_each'] == 3
    assert report['odds_available'] == 3
    assert all(next(x for x in enriched if x['event_id'] == k).get('betting')
               for k in ('eligible', 'shallow', 'top60'))
    assert not next(x for x in enriched if x['event_id'] == 'weak').get('betting')


def test_ranked_top_uses_only_real_pre_start_prices_without_cap():
    rows = [row(f'core{i}', .80-i*.02, 1.60, 2.60, depth=1.0) for i in range(7)]
    rows.append(row('too-short', .90, 1.49, 3.00, depth=1.0))
    sections = select_market_sections(rows, top_limit=None)
    assert len(sections['top_daily_picks']) == 7
    assert {x['event_id'] for x in sections['top_daily_picks']} == {
        f'core{i}' for i in range(7)}
    assert [x['event_id'] for x in sections['prime_picks']] == ['too-short']
    rule = sections['market_selection']['top_daily_rule']
    assert rule['ranked_full_slate'] is True
    assert rule['probability_tiers'] == [.60]
    assert rule['min_odds'] == 1.50
    assert rule['daily_preferred_count'] == 3

def test_value_audit_reports_filter_bottlenecks_without_changing_selection():
    good = row('value-good', .72, 1.90, 2.00, depth=.90, surface1=10, surface2=10)
    low_odds = row('value-low-odds', .72, 1.70, 1.80, depth=.90, surface1=10, surface2=10)
    wide_market = row('value-wide', .72, 1.90, 2.50, depth=.90, surface1=10, surface2=10)
    shallow = row('value-shallow', .72, 1.90, 2.00, depth=.49, surface1=10, surface2=10)
    poor_surface = row('value-surface', .72, 1.90, 2.00, depth=.90, surface1=2, surface2=10)
    no_quote = row('value-no-quote', .72, 1.90, 2.00, depth=.90, surface1=10, surface2=10)
    no_quote.pop('betting', None)
    no_quote.pop('match_winner_market', None)

    sections = select_market_sections([
        good, low_odds, wide_market, shallow, poor_surface, no_quote,
    ])

    assert [item['event_id'] for item in sections['value_picks']] == ['value-good']
    audit = sections['market_selection']['value_audit']
    assert audit['selection_unchanged'] is True
    assert audit['model_rows'] == 6
    assert audit['real_match_winner_quote_attached'] == 5
    assert audit['missing_real_match_winner_quote'] == 1
    assert audit['qualified'] == 1
    assert audit['thresholds'] == {
        'min_probability': .60,
        'min_data_depth': .50,
        'min_surface_matches_each': 3,
        'min_odds': 1.80,
        'max_two_way_odds_difference': .15,
    }
    failures = audit['failure_counts_nonexclusive']
    assert failures['odds_below_min'] >= 1
    assert failures['odds_spread_above_max'] >= 1
    assert failures['data_depth_below_min'] >= 1
    assert failures['surface_sample_below_min'] >= 1


def test_prime_display_ranking_blends_probability_and_relative_odds_without_changing_pool():
    rows = [
        row("elite-low-price", .90, 1.08, 4.00, depth=1.0),
        row("strong-tiny-price", .86, 1.02, 5.00, depth=1.0),
        row("strong-better-price", .85, 1.49, 2.80, depth=1.0),
        row("mid-price", .84, 1.20, 3.80, depth=1.0),
        row("weak-high-price", .74, 1.44, 2.90, depth=1.0),
    ]
    sections = select_market_sections(rows)
    ids = [x["event_id"] for x in sections["prime_picks"]]
    assert set(ids) == {x["event_id"] for x in rows}
    assert ids.index("elite-low-price") < ids.index("weak-high-price")
    assert ids.index("strong-better-price") < ids.index("strong-tiny-price")
    rule = sections["market_selection"]["prime_rule"]
    assert rule["display_ranking_only"] is True
    assert rule["eligibility_pool_unchanged"] is True
    assert rule["display_weights"] == {"probability_percentile": .75, "odds_percentile": .25}


def test_uncapped_odds_enrichment_attempts_every_eligible_match_before_budget():
    provider = _OddsProvider()
    rows = [
        row(f"uncapped-{i}", .75 + i * .01, 1.8, 2.2, depth=.95,
            surface1=10, surface2=10)
        for i in range(5)
    ]
    for item in rows:
        item.pop("betting", None)
        item.pop("match_winner_market", None)
    enriched, report = enrich_current_betting_day_odds(
        provider, rows, now=datetime(2026, 9, 7, 8, tzinfo=timezone.utc),
        max_events=-1,
    )
    assert len(provider.called) == 5
    assert report["eligible_candidates"] == 5
    assert report["limited_out"] == 0
    assert report["odds_available"] == 5
    assert all(item.get("betting") for item in enriched)



def test_top_has_no_cap_and_preserves_model_adjusted_probability():
    rows = [row(f'strong{i}', .91-.01*i, 1.60, 2.60, depth=1.0)
            for i in range(6)]
    rows.append(row("fallback78", .78, 1.75, 3.00, depth=1.0))
    selection = select_market_sections(rows, top_limit=None)
    picks = selection['top_daily_picks']
    assert len(picks) == 7
    assert any(x['event_id'] == 'fallback78' for x in picks)
    assert all(abs(x['probability'] - x['raw_model_probability']) < 1e-12 for x in picks)
    assert selection['market_selection']['selection_counts']['all_qualifying_above_active_tier']


def test_all_four_quality_qualified_selections_are_ordered_in_top():
    rows = [row("a80", .81, 1.60, 3.00, depth=1.0),
            row("b78", .78, 1.60, 3.00, depth=1.0),
            row("c78", .79, 1.60, 3.00, depth=1.0),
            row("d75", .75, 1.60, 3.00, depth=1.0)]
    result = select_market_sections(rows, top_limit=None)
    assert [x['event_id'] for x in result['top_daily_picks']] == ['a80','c78','b78','d75']
    assert result['market_selection']['selection_counts']['active_top_probability_floor'] == .60


def test_top_uses_quality_ranking_not_old_80_78_75_70_cascade():
    rows = [row("a80", .80, 1.60, 3.00, depth=1.0),
            row("b78", .78, 1.60, 3.00, depth=1.0),
            row("c75", .75, 1.60, 3.00, depth=1.0),
            row("d70", .70, 1.60, 3.00, depth=1.0)]
    result = select_market_sections(rows, top_limit=None)
    assert [x["event_id"] for x in result["top_daily_picks"]] == ['a80','b78','c75','d70']
    rows[2] = row("c69", .69, 1.60, 3.00, depth=1.0)
    rows[3] = row("d59", .59, 1.60, 3.00, depth=1.0)
    result = select_market_sections(rows, top_limit=None)
    assert [x["event_id"] for x in result["top_daily_picks"]] == ['a80','b78','c69']
    assert result['market_selection']['selection_counts']['top_daily_shortfall'] == 0


def test_top_never_bypasses_150_price_and_safe_evidence_backup():
    rows = [row("valid", .75, 1.50, 3.00, depth=1.0, surface1=5, surface2=5),
            row("backup75", .77, 1.60, 3.00, depth=.75, surface1=3, surface2=3),
            row("backup77", .76, 1.60, 3.00, depth=.78, surface1=4, surface2=4),
            row("short", .85, 1.49, 3.00, depth=1.0),
            row("shallow", .90, 1.60, 3.00, depth=.29),
            row("no-surface", .90, 1.60, 3.00, depth=1.0, surface1=2)]
    result = select_market_sections(rows)
    assert {x['event_id'] for x in result['top_daily_picks']} == {
        'valid'}
    assert result['market_selection']['selection_counts']['top_fallback_added'] == 0
    assert result['market_selection']['selection_counts']['top_daily_shortfall'] == 2

def test_provider_partial_name_cannot_guess_player_side():
    # The older substring matcher mapped "Anna" to "Ann" and lost a side.
    payload = {'markets': [{'marketName': 'Full time', 'choices': [
        {'choiceName': 'Anna', 'fractionalValue': 1.55},
        {'choiceName': 'Ann', 'fractionalValue': 2.40},
    ]}]}
    market = extract_match_winner_odds(payload, 'Ann', 'Anna')
    assert market is not None
    assert market['player1_odds'] == 2.40
    assert market['player2_odds'] == 1.55

    # Ambiguous abbreviations do not get an invented winner/side.
    ambiguous = {'markets': [{'marketName': 'Full time', 'choices': [
        {'choiceName': 'Ali', 'fractionalValue': 1.70},
        {'choiceName': 'Alice', 'fractionalValue': 2.10},
    ]}]}
    assert extract_match_winner_odds(ambiguous, 'Alina', 'Alice') is None


def test_new_odds_enrichment_skips_already_started_events():
    now = datetime(2026, 9, 7, 8, tzinfo=timezone.utc)
    old = row('already-started', .83, 1.80, 2.20, depth=1.0)
    future = row('future', .81, 1.80, 2.20, depth=1.0)
    old['scheduled_at'] = '2026-09-07T07:59:00+00:00'
    for item in (old, future):
        item.pop('betting', None)
        item.pop('match_winner_market', None)
    provider = _OddsProvider()
    enriched, report = enrich_current_betting_day_odds(
        provider, [old, future], now=now,
    )
    assert provider.called == [('future', 1)]
    assert report['started_predictions_skipped'] == 1
    assert report['eligible_candidates'] == 1
    assert 'betting' not in enriched[0]
    assert enriched[1]['betting']['captured_at'] == now.isoformat()


def test_top_chooses_more_market_consistent_candidate_over_extreme_model_probability():
    # Both cards have valid, same-source two-way prices; high model probability
    # alone must no longer dominate if the paired bookmaker market disagrees.
    agreed = row('consensus', .73, 1.55, 2.60, depth=1.0, rank1=120, rank2=700)
    disputed = row('disputed', .79, 1.95, 1.90, depth=1.0, rank1=120, rank2=700)
    sections = select_market_sections([disputed, agreed])
    assert sections['top_daily_picks'][0]['event_id'] == 'consensus'


def test_morning_same_original_top_offer_across_feed_and_publication_without_other_market_changes():
    from tbt.services.market_selection import annotate_market_publication_candidates, attach_market_sections_to_feed
    rows = [row(f'day-{i}', .83-i*.025, 1.55, 2.60, depth=1.0) for i in range(8)]
    rows.append(row('value', .74, 1.90, 2.00, depth=1.0))
    aces = [{'event_id':'day-0', 'market':'aces','selection_id':'p1',
             'selection':'Alpha', 'odds':1.70,'price_contract':'projection_only'}]
    ledger = annotate_market_publication_candidates(rows, ace_picks=aces)
    rendered = attach_market_sections_to_feed({'upcoming': []}, ledger, ace_picks=aces)
    top_ids = [x['event_id'] for x in rendered['top_daily_picks']]
    assert len(top_ids) == 5
    for source in ledger:
        pubs = [p for p in source.get('market_publication_candidates', [])
                if p.get('market') == 'match_winner' and p.get('section') == 'top_daily']
        assert bool(pubs) == (source['event_id'] in top_ids)
    assert [x['event_id'] for x in rendered['value_picks']] == ['value']
    assert rendered['ace_picks'] == aces
    assert 'top1_picks' not in rendered and 'top3_picks' not in rendered



def test_public_offer_day_filters_before_top_limit_and_aligns_publication_audit():
    """High-scoring tomorrow fixtures must not occupy the three today's TOP slots."""
    from tbt.services.market_selection import (
        annotate_market_publication_candidates, attach_market_sections_to_feed,
    )

    today = [
        row(f'today-{i}', .74 - .01 * i, 1.60, 2.50, depth=1.0)
        for i in range(3)
    ]
    tomorrow = [
        row(f'tomorrow-{i}', .79 - .01 * i, 1.60, 2.50, depth=1.0)
        for i in range(3)
    ]
    for fixture in tomorrow:
        fixture['scheduled_at'] = '2026-09-08T12:00:00+00:00'
        fixture['created_at'] = '2026-09-08T06:00:00Z'
        fixture['betting']['betting_day'] = '2026-09-08'
        fixture['betting']['captured_at'] = '2026-09-08T07:00:00Z'

    candidates = tomorrow + today
    unscoped = select_market_sections(candidates)
    assert {x['event_id'] for x in unscoped['top_daily_picks']} == {
        'tomorrow-0', 'tomorrow-1', 'tomorrow-2', 'today-0', 'today-1',
    }

    scoped = select_market_sections(candidates, public_offer_day='2026-09-07')
    assert {x['event_id'] for x in scoped['top_daily_picks']} == {
        'today-0', 'today-1', 'today-2',
    }
    assert scoped['market_selection']['selection_counts']['top_daily'] == 3
    assert not scoped['prime_picks'] and not scoped['value_picks']

    annotated = annotate_market_publication_candidates(
        candidates, public_offer_day='2026-09-07'
    )
    by_id = {x['event_id']: x for x in annotated}
    assert all(not by_id[x['event_id']]['market_publication_candidates'] for x in tomorrow)
    assert all(
        any(publication['section'] == 'top_daily'
            for publication in by_id[x['event_id']]['market_publication_candidates'])
        for x in today
    )
    serving = attach_market_sections_to_feed(
        {'upcoming': []}, annotated, public_offer_day='2026-09-07'
    )
    assert {x['event_id'] for x in serving['top_daily_picks']} == {
        'today-0', 'today-1', 'today-2',
    }

    replay = build_selection_candidate_snapshot(
        candidates, generated_at=datetime(2026, 9, 7, 9, tzinfo=timezone.utc),
        public_offer_day='2026-09-07',
    )
    assert replay['scope']['all_singles_selector_inputs'] == 6
    by_id = {x['event_id']: x for x in replay['rows']}
    assert all(by_id[x['event_id']]['selected_section'] == 'top_daily' for x in today)
    assert all(by_id[x['event_id']]['selected_section'] is None for x in tomorrow)


def test_public_offer_day_matches_bratislava_six_am_boundary_and_fails_closed():
    from tbt.services.market_selection import _belongs_to_public_offer_day

    def fixture(stamp):
        return {'scheduled_at': stamp}

    assert _belongs_to_public_offer_day(
        fixture('2026-11-15T05:00:00Z'), '2026-11-15'
    )
    assert not _belongs_to_public_offer_day(
        fixture('2026-11-15T04:59:59Z'), '2026-11-15'
    )
    assert not _belongs_to_public_offer_day(
        fixture('2026-11-16T03:30:00Z'), '2026-11-15'
    )
    assert not _belongs_to_public_offer_day(
        fixture('2026-11-15T12:00:00'), '2026-11-15'
    )
    assert not _belongs_to_public_offer_day(fixture('invalid'), '2026-11-15')
    # DST switch: the 06:00 local boundary is 05:00 UTC in October.
    assert not _belongs_to_public_offer_day(
        fixture('2026-10-25T04:59:59Z'), '2026-10-25'
    )
    assert _belongs_to_public_offer_day(
        fixture('2026-10-25T05:00:00Z'), '2026-10-25'
    )


def test_expanded_tour_categories_generate_top_value_and_acca():
    # Same proven pre-match prices and evidence rules for every division.
    # LOCKS/ACCA (legacy key prime) keeps its pre-#1753 universe: all levels.
    rows = []
    for key, competition, tour, tournament in [
        ("atp-main", "ATP", "ATP", "ATP 500"),
        ("ch50", "Challenger", "ATP", "ATP Challenger 50"),
        ("ch175", "Challenger", "ATP", "ATP Challenger 175"),
        ("w125", "WTA 125", "WTA", "WTA 125"),
        ("bjk", "BJK Cup", "WTA", "Billie Jean King Cup"),
        ("davis", "Davis Cup", "ATP", "Davis Cup"),
    ]:
        card = row(key, .75, 1.60, 2.50, depth=1.0, surface1=5, surface2=5)
        card.update(competition=competition, tour=tour, tournament=tournament)
        rows.append(card)
    value = row("value-challenger", .70, 1.90, 2.00, depth=1.0, surface1=3, surface2=3)
    value.update(competition="Challenger", tour="ATP", tournament="ATP Challenger 100")
    rows.append(value)
    value_cup = row("value-bjk", .72, 1.92, 2.00, depth=1.0, surface1=3, surface2=3)
    value_cup.update(competition="BJK Cup", tour="WTA", tournament="Billie Jean King Cup")
    rows.append(value_cup)
    cup_short = row("cup-short", .90, 1.30, 3.50, depth=1.0)
    cup_short.update(competition="Davis Cup", tour="ATP", tournament="Davis Cup")
    rows.append(cup_short)
    main_short = row("main-short", .90, 1.30, 3.50, depth=1.0)
    rows.append(main_short)
    from copy import deepcopy
    original = deepcopy(rows)
    out = select_market_sections(rows, top_limit=None)
    assert {r["event_id"] for r in out["top_daily_picks"]} == {
        "atp-main", "ch50", "ch175", "w125", "bjk", "davis"
    }
    published = select_market_sections(rows)
    assert len(published["top_daily_picks"]) == 5
    assert published["top_daily_picks"][0]["event_id"] == "atp-main"
    assert {r["event_id"] for r in out["value_picks"]} == {"value-challenger", "value-bjk"}
    assert {r["event_id"] for r in out["prime_picks"]} == {"main-short", "cup-short"}
    assert rows == original


def test_extended_cup_and_challenger_classification_is_fail_closed():
    from tbt.services.top_policy import competition_group
    assert competition_group({"competition": "Challenger", "tour": "ATP",
                              "tournament": "ATP Challenger 75"}) == "Challenger"
    assert competition_group({"competition": "WTA 125", "tour": "WTA"}) == "WTA 125"
    assert competition_group({"tour": "WTA", "tournament": "Billie Jean King Cup"}) == "BJK Cup"
    assert competition_group({"tour": "ATP", "tournament": "Davis Cup"}) == "Davis Cup"
    assert competition_group({"tour": "ATP", "tournament": "Billie Jean King Cup"}) == "unknown"
    assert competition_group({"tour": "WTA", "tournament": "Davis Cup"}) == "unknown"
    assert competition_group({"tour": "ATP", "tournament": "ITF M15 Challenger"}) == "ITF"


def test_explicit_top60_and_value60_boundaries_without_forced_fill():
    from copy import deepcopy
    cards = [
        row("top-under-60", .5999, 1.60, 2.60, depth=1.0),
        row("top-at-60", .60, 1.60, 2.60, depth=1.0),
        row("value-under-60", .5999, 1.90, 2.00, depth=1.0),
        row("value-at-60", .60, 1.90, 2.00, depth=1.0),
        row("value-above-60", .6499, 1.90, 2.00, depth=1.0),
    ]
    before = deepcopy(cards)
    result = select_market_sections(cards, top_min_probability=.50, value_min_probability=.50)
    assert [x["event_id"] for x in result["top_daily_picks"]] == ["top-at-60"]
    assert {x["event_id"] for x in result["value_picks"]} == {"value-at-60", "value-above-60"}
    assert result["market_selection"]["selection_counts"]["top_daily_shortfall"] == 2
    assert result["market_selection"]["top_daily_rule"]["core_min_probability"] == .60
    assert result["market_selection"]["value_rule"]["min_probability"] == .60
    assert cards == before


def test_locks_not_empty_off_season_with_only_lower_divisions():
    # 22. 11.-4. 12. 2026 regression: no ATP/WTA main-tour matches left LOCKS
    # empty although proven short prices existed on Challenger/WTA 125/ITF.
    rows = []
    for key, competition, tour, tournament in [
        ("ch", "Challenger", "ATP", "ATP Challenger 75"),
        ("w125", "WTA 125", "WTA", "WTA 125"),
        ("itf", "ITF Men", "ITF", "ITF M25"),
    ]:
        card = row(key, .90, 1.30, 3.50, depth=1.0)
        card.update(competition=competition, tour=tour, tournament=tournament)
        rows.append(card)
    out = select_market_sections(rows)
    assert {r["event_id"] for r in out["prime_picks"]} == {"ch", "w125", "itf"}
    # Price policy is unchanged: 1.50 and above never enters LOCKS.
    high = row("ch-high", .90, 1.50, 3.50, depth=1.0)
    high.update(competition="Challenger", tour="ATP", tournament="ATP Challenger 75")
    assert select_market_sections([high])["prime_picks"] == []


def test_private_shadow_2266(monkeypatch):
    from copy import deepcopy
    from tbt.services.value_shadow_2266 import capture
    monkeypatch.setenv("TBT_VALUE_SERVE_RETURN", "true")
    monkeypatch.setenv("TBT_VALUE_LEVELS", "ATP,ITF-M")
    cards = [dict(row(str(i), .70, 1.90, 2.05), serve_return_edge=e)
             for i, e in enumerate([None, -.09, .07])]
    cards.append(dict(row("w", .70, 1.90, 2.05), tour="WTA", competition="WTA"))
    live = select_market_sections(cards)["value_picks"]
    saved = deepcopy((cards, live))
    args = dict(now=datetime(2026, 9, 7, 8, tzinfo=timezone.utc), day="2026-09-07")
    batch = capture({"snapshots": []}, cards, live, **args)
    assert [r["variant"] for r in batch["rows"]] == ["live"] + ["shadow_2266"] * 3
    assert {r["event_id"] for r in batch["rows"]} == {"0", "1", "2"}
    assert all(r["edge"] and r["competition"] == "ATP" for r in batch["rows"])
    assert capture({"snapshots": [{"shadow_2266": batch}]}, cards, live, **args) is None
    assert (cards, live) == saved
    assert select_market_sections(cards)["value_picks"] == live
    for hour in (6, 12):
        args["now"] = args["now"].replace(hour=hour)
        assert capture({"snapshots": []}, cards, live, **args) is None


def test_live_top_150_floor_even_when_short_and_legacy_flags_present(monkeypatch):
    monkeypatch.setenv("TBT_TOP_LOW_ODDS_FILL", "1.40")
    monkeypatch.setenv("TBT_TOP_LOW_ODDS_FLOOR", "1.40")
    for odds in (1.35, 1.40, 1.45, 1.49, 1.50):
        sections = select_market_sections([row("boundary", .8, odds, 3.0)], top_min_odds=1.4)
        assert bool(sections["top_daily_picks"]) == (odds >= 1.50)
        assert bool(sections["prime_picks"]) == (odds < 1.50)


def test_primary_audit_distinguishes_unrequested_rows_from_missing_quotes():
    from morning_prices import public_odds_report

    def candidate(key, **kwargs):
        item = row(key, .90, 1.60, 2.60, **kwargs)
        item.pop('betting', None)
        item.pop('match_winner_market', None)
        item['blinq_probability'] = .80
        return item

    rows = [
        candidate('strong'), candidate('strong'),
        candidate('top-only', depth=.30),
        candidate('depth', depth=.29), candidate('surface', surface2=1),
        dict(candidate('weak', depth=.29), blinq_probability=.51),
        dict(candidate('old'), scheduled_at='2026-09-07T07:00:00Z'),
        dict(candidate('later'), scheduled_at='2026-09-08T12:00:00Z'),
        dict(candidate('no-time'), scheduled_at=None),
    ]
    provider = _OddsProvider()
    _, report = enrich_current_betting_day_odds(
        provider, rows, now=datetime(2026, 9, 7, 8, tzinfo=timezone.utc), max_events=1)
    report['ineligible_standard_first_failure']['private'] = 999
    counts = public_odds_report(report)
    assert counts['input_rows'] == 9 and counts['indexed_rows'] == 8
    assert counts['outside_window_or_unscheduled'] == 2
    assert counts['started_predictions_skipped'] == 1
    assert counts['ineligible_standard_first_failure'] == dict(probability=1, depth=1, surface=1)
    assert counts['eligible_candidates'] == 2 and counts['limited_out'] == 1
    assert counts['odds_requested'] == 1 and counts['missing_event_id_skipped'] == 0
    assert provider.called == [('strong', 1)]


@pytest.mark.parametrize('mode,threshold,enabled,minimum', [
    ('yes', '.081', True, .081), ('false', 'invalid', False, .06), ('on', '-1', True, 0.0),
])
def test_private_sr_capture_is_prematch_only(monkeypatch, mode, threshold, enabled, minimum):
    monkeypatch.setenv('TBT_VALUE_SERVE_RETURN', mode)
    monkeypatch.setenv('TBT_VALUE_SERVE_RETURN_MIN', threshold)
    now = datetime(2026, 9, 7, 8, tzinfo=timezone.utc)
    rows = [row(str(i), .72, 1.60, 2.50) for i in range(10)]
    for item, edge in zip(rows, [-.095, 0, None, float('nan'), True, .10, .11, .13, .14]):
        item['serve_return_edge'] = edge
    rows[5]['scheduled_at'] = now.isoformat()
    rows[6]['created_at'] = '2026-09-07T08:01:00Z'
    rows[7]['created_at'] = None
    rows[8]['scheduled_at'] = '2026-09-07T09:00:00'
    rows[0].pop('betting')
    from copy import deepcopy
    original = deepcopy(rows)
    snapshot = build_selection_candidate_snapshot(rows, generated_at=now)
    assert rows == original
    assert snapshot['value_serve_return'] == dict(enabled=enabled, minimum=minimum)
    saved = snapshot['rows']
    assert [r['serve_return_edge'] for r in saved[:3]] == [-.095, 0, None]
    assert all('serve_return_edge' not in r for r in saved[3:])
