from tbt.services.market_anchored_rank import top_steam_violation, selected_opening_odds
from tbt.services.offer_shadow import VARIANTS, VARIANT_LABELS

ON = {"TBT_TOP_MAX_ODDS": "1.60", "TBT_TOP_REQUIRE_STEAM": "true", "TBT_TOP_MIN_MARKET_GAP": "0.01"}


def card(odds=1.55, opening=1.65, prob=0.68, other=2.4):
    return {"odds": odds, "probability": prob,
            "match_winner_market": {"player1_odds": odds, "player2_odds": other,
                                    "player1_opening_odds": opening, "player2_opening_odds": 2.2}}


def test_default_off():
    assert not top_steam_violation(card(odds=1.9, opening=None), 0.6, env={})


def test_passes_istota():
    assert not top_steam_violation(card(), 0.62, env=ON)


def test_max_odds():
    assert top_steam_violation(card(odds=1.65, opening=1.8), 0.6, env=ON)


def test_no_move_or_missing_opening():
    assert top_steam_violation(card(opening=1.56), 0.62, env=ON)
    assert top_steam_violation(card(opening=None), 0.62, env=ON)


def test_model_must_beat_market():
    assert top_steam_violation(card(prob=0.62), 0.62, env=ON)
    assert top_steam_violation(card(), None, env=ON)


def test_side_detection_player2():
    c = {"odds": 1.5, "match_winner_market": {"player1_odds": 2.6, "player2_odds": 1.5,
                                              "player1_opening_odds": 2.3, "player2_opening_odds": 1.62}}
    assert selected_opening_odds(c) == (1.62, 1.5)


def test_shadow_variant_registered():
    assert VARIANTS["top_istota"]["TBT_TOP_MAX_ODDS"] == "1.60"
    assert "top_istota" in VARIANT_LABELS
