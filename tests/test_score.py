from tbt.providers.score import parse_event_score


def event(home_score, away_score):
    return {
        "homeScore": home_score,
        "awayScore": away_score,
    }


def test_parse_structured_bo3_score_counts_sets_games_and_tiebreaks():
    payload = event(
        {"current": 2, "period1": 6, "period2": 3, "period3": 7},
        {"current": 1, "period1": 4, "period2": 6, "period3": 6},
    )
    stats = parse_event_score(payload, home_is_player1=True, best_of=3)
    assert stats["p1_sets_won"] == 2
    assert stats["p2_sets_won"] == 1
    assert stats["p1_games_won"] == 16
    assert stats["p2_games_won"] == 16
    assert stats["total_sets"] == 3
    assert stats["total_games"] == 32
    assert stats["tiebreak_sets"] == 1
    assert stats["deciding_set"] == 1
    assert stats["straight_sets"] == 0
    assert stats["p1_first_set_won"] == 1
    assert stats["p1_set1_games"] == 6
    assert stats["p1_set2_games"] == 3
    assert stats["p1_second_set_won"] == 0
    assert stats["p2_second_set_won"] == 1


def test_parse_score_respects_canonical_player_orientation():
    payload = event(
        {"current": 0, "period1": 4, "period2": 4},
        {"current": 2, "period1": 6, "period2": 6},
    )
    stats = parse_event_score(payload, home_is_player1=False, best_of=3)
    assert stats["p1_sets_won"] == 2
    assert stats["p2_sets_won"] == 0
    assert stats["p1_games_won"] == 12
    assert stats["p2_games_won"] == 8
    assert stats["p1_first_set_won"] == 1
    assert stats["straight_sets"] == 1


def test_parse_score_returns_empty_without_structured_periods():
    assert parse_event_score({"homeScore": {"current": 2}, "awayScore": {"current": 0}}, home_is_player1=True, best_of=3) == {}

def test_deciding_match_tiebreak_points_and_games():
    for h, a in [({"period3": 14}, {"period3": 12}),
                 ({"period3": 1, "period3TieBreak": 14}, {"period3": 0, "period3TieBreak": 12})]:
        score = parse_event_score(event(dict(current=2, period1=6, period2=3, **h),
                                        dict(current=1, period1=4, period2=6, **a)),
                                  home_is_player1=False, best_of=3, match_tiebreak=True)
        assert [score[k] for k in ("total_sets","total_games","p2_set3_games","p2_set3_tiebreak_points")] == [3,20,1,14]


def test_invalid_or_unproven_match_tiebreak_fails_closed():
    import pytest
    from tbt.errors import ProviderError
    for h,a,flag in [
        ({"period3":10}, {"period3":9}, True),
        ({"period3":1,"period3TieBreak":7},{"period3":0,"period3TieBreak":10},True),
        ({"period3":10}, {"period3":8}, False),
    ]:
        with pytest.raises(ProviderError):
            parse_event_score(event(dict(current=2,period1=6,period2=4,**h),
                                    dict(current=1,period1=4,period2=6,**a)),
                              home_is_player1=True, best_of=3, match_tiebreak=flag)
