from tbt.services.bracket_presentation import build_index, enrich_draws


def test_existing_draw_joins_profiles_across_rounds_and_quotes_by_exact_fixture_and_pair():
    profiles = {"12": {"rank": 959, "country_code": "US"}, "34": {"country_code": "AR", "rank": 1605}}
    feed = {"upcoming": [{"event_id": 88, "player1": {"id": 34}, "player2": {"id": 12},
                          "match_winner_market": {"player1_odds": 1.85, "player2_odds": 2.05}}]}
    def match(event_id, ids, winner=""):
        return {"event_id": event_id, "winner_id": winner, "players": [{"id": pid} for pid in ids]}
    matches = [match("88", ["12", "34"]), match("", ["34", "12"]), match("88", ["12", "11"]),
               match("88", ["12", "34"], "12")]
    payload = {"tournaments": [{"draws": [{"rounds": [{"matches": matches}]}]}]}
    enrich_draws(payload, build_index(profiles, feed))
    assert matches[0]["players"][0] == {"id": "12", "rank": 959, "country_code": "US", "match_winner_odds": 2.05}
    assert matches[0]["players"][1]["match_winner_odds"] == 1.85
    assert matches[1]["players"][0]["rank"] == 1605
    assert all("match_winner_odds" not in p for m in matches[1:] for p in m["players"])
    assert matches[2]["players"][1] == {"id": "11"}
