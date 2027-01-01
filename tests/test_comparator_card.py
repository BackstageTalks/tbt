from datetime import datetime, timedelta, timezone

from tbt.data.court_speed import court_speed_display_prior
from tbt.schemas import MatchRecord
from tbt.services.comparator_card import match_card_context


NOW = datetime(2026, 11, 27, tzinfo=timezone.utc)


def test_fixture_context_only_exposes_exact_future_authorized_predictions():
    result = {"best_of": 3, "player1": {"player_id": "11"}, "player2": {"player_id": "22"},
              "tour": "atp", "surface": "hard",
              "_court_speed_display": {"as_of": NOW.isoformat(), "venues": {
                  "atp|fixture open|hard": {"value": 104.2, "matches": 7, "scope": "venue_history"}
              }}}
    row = {"best_of": 3, "event_id": "1", "player1": {"id": "22"}, "player2": {"id": "11"},
           "tour": "ATP", "surface": "hard", "indoor": False, "tournament": "Fixture Open",
           "scheduled_at": (NOW + timedelta(hours=1)).isoformat(),
           "issued_at": NOW.isoformat(), "publication_status": "published", "selection_id": "11",
           "blinq_probability": 0.67, "odds": 1.82}
    context = match_card_context(result, feed={"daily_picks": [row], "upcoming": [row]}, event_id="1", now=NOW)
    assert context["setting"] == "outdoor"
    assert context["court_speed"]["value"] == 104.2
    assert (context["blinq_probability"], context["odds"], context["selection_id"]) == (.67, 1.82, "11")
    for feed, event_id, now in (
        ({"upcoming": [row]}, "1", NOW),
        ({"daily_picks": [row]}, "2", NOW),
        ({"daily_picks": [row]}, "1", NOW + timedelta(hours=1)),
        ({"daily_picks": [{**row, "player1": {"id": "33"}}]}, "1", NOW),
        ({"daily_picks": [row, {**row, "odds": 1.97}]}, "1", NOW),
        ({"daily_picks": [{**row, "issued_at": (NOW + timedelta(minutes=1)).isoformat()}]}, "1", NOW),
    ):
        hidden = match_card_context(result, feed=feed, event_id=event_id, now=now)
        assert hidden["odds"] is None and hidden["blinq_probability"] is None


def test_venue_prior_ignores_target_and_requires_minimum_sample():
    rows = [MatchRecord(
        match_id=str(i), tour="atp", scheduled_at=NOW - timedelta(days=i),
        player1_id="11", player1_name="A", player2_id="22", player2_name="B",
        surface="hard", tournament="Fixture Open" if i < 6 else "Other",
        winner_id="11", status="completed", stats={"p1_service_points_won": 0.7},
    ) for i in range(21)]
    rows[0].stats["p1_service_points_won"] = 100.0
    prior = court_speed_display_prior(rows, NOW)["venues"]["atp|fixture open|hard"]
    assert prior == {"value": 100.0, "matches": 5, "scope": "venue_history"}
    assert "atp|fixture open|hard" not in court_speed_display_prior(rows[2:], NOW)["venues"]


def test_offer_visibility_is_rechecked_per_caller_on_shared_pair_cache(monkeypatch):
    from types import SimpleNamespace
    import function_app as api

    now = datetime.now(timezone.utc)
    row = {"best_of": 3, "event_id": "123", "player1": {"id": "11"}, "player2": {"id": "22"},
           "surface": "hard", "tour": "ATP",
           "scheduled_at": (now + timedelta(hours=2)).isoformat(),
           "issued_at": (now - timedelta(minutes=2)).isoformat(), "publication_status": "published",
           "winner_id": "11", "blinq_probability": .72, "odds": 1.8}
    compared = {"player1": {"player_id": "11"}, "player2": {"player_id": "22"},
                "surface": "hard", "tour": "atp", "match_context": {}}
    calls = []
    monkeypatch.setattr(api, "_comparator_user", lambda req, feature: ({}, None))
    monkeypatch.setattr(api, "_COMPARATOR_RESULT_CACHE", {})
    monkeypatch.setattr(api, "_load_comparator_players", lambda: {"generated_at": "test", "model_version": "v"})
    monkeypatch.setattr(api, "load_pair_artifact", lambda *a, **kw: {"court_speed_display": {"venues": {}}})
    monkeypatch.setattr(api, "compare_from_artifact", lambda *a, **kw: (calls.append(1) or dict(compared)))
    monkeypatch.setattr(api, "_authorized_feed_payload",
                        lambda req: {"daily_picks": [row]} if req.account == "allowed" else {"upcoming": [row]})
    monkeypatch.setattr(api, "response", lambda body, status=200: body)
    payload = {"player1_id": "11", "player2_id": "22", "event_id": "123",
               "tour": "atp", "surface": "hard"}

    def make_request(account):
        return SimpleNamespace(params={}, get_json=lambda: payload, account=account)

    first = api.comparator_compare(make_request("allowed"))
    second = api.comparator_compare(make_request("hidden"))
    assert first["cache"] == "miss" and first["match_context"]["odds"] == 1.8
    assert second["cache"] == "hit" and second["match_context"]["odds"] is None
    assert second["match_context"]["blinq_probability"] is None
    assert "_court_speed_display" not in first and "_court_speed_display" not in second
    assert calls == [1]

def test_twenty_issued_matches_match_authorized_offer_on_cold_and_warm_requests(monkeypatch):
    from types import SimpleNamespace
    import function_app as api
    now = datetime.now(timezone.utc)
    rows = []
    for i in range(20):
        players = [{"id": str(100 + 2*i+j)} for j in range(2)]
        model = (55+i)/100
        selection = i % 2
        for j, player in enumerate(players):
            player["probability"] = model if j == selection else 1-model
        rows.append({"best_of": 3, "event_id": str(1000+i), "player1": players[0], "player2": players[1],
                     "tour": "ATP", "surface": "hard", "scheduled_at": (now+timedelta(days=1)).isoformat(),
                     "issued_at": (now-timedelta(hours=1)).isoformat(), "publication_status": "published",
                     "betting": {"market": "match_winner", "selection_id": players[selection]["id"],
                                 "odds": (150+i)/100, "model_probability": model, "blinq_probability": model-.03}})
    monkeypatch.setattr(api, "_comparator_user", lambda *args: ({}, None))
    monkeypatch.setattr(api, "_COMPARATOR_RESULT_CACHE", {})
    monkeypatch.setattr(api, "_load_comparator_players", lambda: {"generated_at": "fixture", "model_version": "v"})
    monkeypatch.setattr(api, "load_pair_artifact", lambda *args, **kw: {})
    monkeypatch.setattr(api, "compare_from_artifact", lambda _, player1, player2, tour, surface, best_of:
                        {"player1": {"player_id": player1, "probability": .5},
                         "player2": {"player_id": player2, "probability": .5}, "tour": tour, "surface": surface})
    monkeypatch.setattr(api, "_authorized_feed_payload", lambda req: {"top_daily_picks": rows})
    monkeypatch.setattr(api, "response", lambda body, status=200: body)
    for row in rows:
        bet = row["betting"]
        req = SimpleNamespace(params={}, get_json=lambda: {"event_id": row["event_id"], "tour": "atp",
                              "surface": "hard", "player1_id": row["player2"]["id"], "player2_id": row["player1"]["id"]})
        for cache in ("miss", "hit"):
            result = api.comparator_compare(req)
            assert result["cache"] == cache
            context = result["match_context"]
            for field in ("odds", "blinq_probability", "model_probability", "selection_id"):
                assert context[field] == bet[field]
            assert result["player1"]["probability"] == row["player2"]["probability"]
            assert result["player2"]["probability"] == row["player1"]["probability"]

        other = SimpleNamespace(params={}, get_json=lambda: {**req.get_json(), "best_of": 5})
        for cache in ("miss", "hit"):
            simulated = api.comparator_compare(other)
            assert simulated["cache"] == cache
            assert simulated["player1"]["probability"] == .5
            assert simulated["match_context"]["odds"] is None
            assert simulated["match_context"]["selection_id"] is None
        row["best_of"] = 5
        assert api.comparator_compare(req)["player1"]["probability"] == .5
        assert api.comparator_compare(other)["player1"]["probability"] == row["player2"]["probability"]
        row["best_of"] = 3


def test_clay_hall_comes_from_the_authorized_fixture_and_has_its_own_cache(monkeypatch):
    from types import SimpleNamespace
    import function_app as api
    row = {"best_of": 3, "event_id": "123", "player1": {"id": "11"}, "player2": {"id": "22"}, "tour": "ATP", "surface": "clay", "indoor": True,
           "scheduled_at": (datetime.now(timezone.utc) + timedelta(days=1)).isoformat()}
    calls, said = [], []
    monkeypatch.setattr(api, "_comparator_user", lambda *args: ({}, None))
    monkeypatch.setattr(api, "_COMPARATOR_RESULT_CACHE", {})
    monkeypatch.setattr(api, "_load_comparator_players", lambda: {"generated_at": "fixture", "model_version": "v"})
    monkeypatch.setattr(api, "load_pair_artifact", lambda *args, **kw: {})
    monkeypatch.setattr(api, "compare_from_artifact", lambda *a, **kw: calls.append(kw.get("indoor")) or {
        "player1": {"player_id": kw["player1"]}, "player2": {"player_id": kw["player2"]}, "surface": "clay", "tour": "atp"})
    feed, loads = {"upcoming": [row]}, []
    monkeypatch.setattr(api, "_authorized_feed_payload", lambda req: loads.append(1) or feed)
    monkeypatch.setattr(api, "response", lambda body, status=200: body)

    def ask(event_id, player="22"):
        body = {"player1_id": "11", "player2_id": player, "event_id": event_id, "tour": "atp", "surface": "clay"}
        loads.clear()
        answer = api.comparator_compare(SimpleNamespace(params={}, get_json=lambda: body))
        assert len(loads) == 1, "the model and the card read one authorized snapshot"
        said.append(answer["match_context"]["setting"])
        return answer["cache"]

    assert [ask("123"), ask("123"), ask("124"), ask("123", "33")] == ["miss", "hit", "miss", "miss"]
    assert calls == [True, None, None]
    assert said == ["indoor", "indoor", None, None]
    good = dict(row)
    for fmt in (5, None, "invalid"):
        row["best_of"] = fmt
        assert ask("123") == "hit" and said[-1] is None
    row.update(good)
    past = (datetime.now(timezone.utc) - timedelta(days=1)).isoformat()
    for change in ({"indoor": None}, {"scheduled_at": past}, {"status": "finished"}, {"tour": "WTA"}, {"surface": "hard"}):
        row.clear()
        row.update({**good, **change})
        api._COMPARATOR_RESULT_CACHE.clear()
        assert ask("123") == "miss" and calls[-1] is None and said[-1] is None, change
    row.clear()
    row.update(good)
    feed["board_upcoming"] = [{**good, "indoor": False}]
    assert ask("123") == "hit" and said[-1] is None, "contradicting rows prove no hall"
    feed.pop("board_upcoming")
    feed["match_statuses"] = {"123": {"status": "win"}}
    assert ask("123") == "hit" and said[-1] is None

    def manual(setting):
        body = {"player1_id": "11", "player2_id": "22", "tour": "atp", "surface": "clay", "setting": setting}
        return api.comparator_compare(SimpleNamespace(params={}, get_json=lambda: body))

    assert manual("indoor")["match_context"] == {"setting": "indoor"}
    assert manual("outdoor")["match_context"] == {"setting": "outdoor"}
    assert manual("invalid") == {"error": "invalid_setting"}
    assert "match_context" not in manual(None)


def test_form_details_survive_pair_index_without_training(tmp_path, monkeypatch):
    from test_comparator_runtime import _history, NOW
    from tbt.models.feature_builder import FeatureBuilder
    from tbt.services import comparator
    from tbt.services.comparator_index import build_comparator_index, load_pair_artifact
    from tbt.services.comparator_runtime import _player_stats

    monkeypatch.setattr(comparator, "export_portable_model", lambda _: {"model_version": "fixture"})
    history = _history()
    history[0].tournament = "Test Cup"
    from types import SimpleNamespace
    source = comparator.build_serving_artifact(SimpleNamespace(feature_names=["elo_diff"]), history, now=NOW)
    db = tmp_path / "compare.sqlite3"
    build_comparator_index(source, db)
    directory = dict(players=source["players"], generated_at=source["generated_at"], model_version="fixture")
    pair = load_pair_artifact(db, directory, player1="a", player2="x", tour="atp")
    state = pair["feature_state"]
    builder = FeatureBuilder.from_state(state)
    from dataclasses import replace
    match = replace(history[0], scheduled_at=NOW, winner_id=None)
    for key, first, score in [("atp:a", True, "2 : 0"), ("atp:x", False, "0 : 2")]:
        details = state["players"][key]["form_details"]
        rows = _player_stats(builder, match, first=first, details=details)["recent_results"]
        assert len(rows) == 10 and rows[-1]["score"] == score
        assert rows[-1]["tournament"] == "Test Cup"
        assert rows[-1]["opponent"] == (match.player2_name if first else match.player1_name)
        assert [r["played_at"] for r in rows] == sorted(r["played_at"] for r in rows)
