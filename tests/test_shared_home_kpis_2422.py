"""Shared home KPI: exact Admin parity, freshness, grants and no row leakage."""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from datetime import datetime, timedelta
import json
import random
from types import SimpleNamespace

import azure.functions as func
import pytest

import function_app as api
from tbt.services import admin_storage, entitlements, results_archive, shared_home_kpis as shared
from tbt.services.dashboard_kpis import ALLOWED_PERIODS, WINDOW_DAYS, selected_dashboard_cards
from tbt.services.result_exclusions import result_bet_id
from test_dashboard_kpi_request_memo_20261115 import NOW, _row
from test_server_entitlements import feed as offer_feed

SHARED = ("rookie", "pro", "elite", "legend", "goat")


def _results(count, seed, now):
    rng = random.Random(seed)
    rows = []
    for index in range(count):
        row = _row(f"e{seed}-{index}", rng.uniform(0, 380),
                   rng.choice(["top_daily", "value", "prime"]), rng.random() < .6)
        pub = row["market_publications"][0]
        for target, field in ((row, "scheduled_at"), (pub, "issued_at")):
            target[field] = (datetime.fromisoformat(target[field]) + (now - NOW)).isoformat()
        pub["odds"] = round(rng.uniform(1.4, 2.4), 2)
        rows.append(row)
    return rows


@pytest.fixture
def world(monkeypatch):
    shared._ENTRIES.clear()
    w = SimpleNamespace(now=NOW, archive=[], statuses={}, excluded=set(), outage=set(),
                        plan="pro", source=offer_feed(), config={"dashboard": {
                            "shared_home_kpis": True, "kpi_cards": [
                                {"metric": "results_success", "period": "7"},
                                {"metric": "auto_success", "period": "auto"},
                                {"metric": "results_avg_odds", "period": "all"},
                                {"metric": "auto_roi", "period": "auto"}]}})
    w.source["performance_windows"] = {str(day): {
        "model": {"n": day, "accuracy": .5 + day / 1000},
        "betting": {"overall": {"n": day, "staked_units": day, "roi": day / 1000, "profit_units": day / 10},
                    "sections": {"top_daily": {"n": day, "avg_odds": 1.5 + day / 1000}}}}
        for day in WINDOW_DAYS}
    # Issued rows stay one object, exactly like the cached serving release.
    w.source["results"] = _results(8, 77, NOW)

    class Table:
        def query_entities(self, _query):
            return [{"RowKey": str(i), "payload": json.dumps({"schema": 1, "rows": {row["event_id"]: row}})}
                    for i, row in enumerate(w.archive)]
    monkeypatch.setattr(results_archive, "_table", lambda _name: Table())
    for index, row in enumerate(w.source["top_daily_picks"]):
        row.update(surface="unknown" if index == 1 else "hard", odds=1.6 + index / 10)

    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return w.now.astimezone(tz)

    def support():
        def item(name, value):
            return (None, api.AdminStorageUnavailable(name)) if name in w.outage else (value, None)
        return {"archive": item("archive", results_archive.load_settled_results_archive()),
                "statuses": item("statuses", {"statuses": deepcopy(w.statuses)}),
                "exclusions": item("exclusions", set(w.excluded)),
                "ui": ((deepcopy(w.config), True, True), None)}

    def verify(_req):
        return w.plan and {"id": "u-" + w.plan, "email_verified": True}

    monkeypatch.setattr(entitlements, "datetime", Clock)
    monkeypatch.setattr(shared, "datetime", Clock)
    for name, value in {
        "_verified_user": verify, "_profile_for": lambda *_a: {},
        "public_account": lambda user, **_k: {
            "id": user["id"], "plan": w.plan, "status": "active", "is_admin": w.plan == "admin"},
        "_access_context_with_daily_allocation": lambda _u, account, *_a: {
            **account},
        "is_admin": lambda _u, _s: w.plan == "admin",
        "_member_result_rules_cached": lambda _c: {},
        "list_project_groups": lambda **_k: {},
        "_read_feed_with_confirmed_aces_ou": lambda **_k: dict(w.source),
        "_visible_issued_feed": lambda data: data,
        "_feed_support_reads_parallel": support, "attach_offer_clv": lambda data: data,
        "selected_dashboard_cards": lambda data, cfg: selected_dashboard_cards(data, cfg, now=w.now),
    }.items():
        monkeypatch.setattr(api, name, value)

    def get(plan, **params):
        w.plan = plan
        result = api.feed(func.HttpRequest("GET", "/api/v1/feed", headers={}, body=b"",
                                           params={"blinq_feed_view": "bootstrap", **params}))
        return result.status_code, json.loads(result.get_body())
    w.get = get
    return w


def _assert_parity(w, plan="pro"):
    admin = w.get("admin")[1]
    status, member = w.get(plan)
    assert status == 200 and member["dashboard_kpi_shared"] is True
    assert "dashboard_kpi_shared" not in admin
    quotes = [r["odds"] for r in admin["daily_picks"] if r.get("surface") not in (None, "", "unknown")]
    for ours, theirs in zip(member["dashboard_kpi_cards"], admin["dashboard_kpi_cards"], strict=True):
        if ours["metric"] == "today_picks":
            theirs = {**theirs, "value": admin["entitlements"]["daily_pick_count"]}
        elif ours["period"] == "today":
            theirs = {**theirs, "value": sum(quotes) / len(quotes) if quotes else None}
        assert ours == theirs
    return [card["value"] for card in member["dashboard_kpi_cards"]]


def test_parity_survives_every_kind_of_change(world):
    w, rng = world, random.Random(2422)
    w.archive = _results(60, 1, w.now)
    filled = 0
    for step in range(260):
        action = rng.randrange(9)
        if action == 0:
            result = rng.choice(w.archive)["market_publications"][0]["result"]
            result["correct"] = not result["correct"]
            result["profit_units"] = .9 if result["correct"] else -1
        elif action == 1 and len(w.archive) > 30:
            w.archive.pop(rng.randrange(len(w.archive)))
        elif action == 2 and len(w.archive) < 90:
            w.archive += _results(3, 100 + step, w.now)
        elif action == 3:
            row = rng.choice(w.archive)
            w.excluded ^= {result_bet_id(row, row["market_publications"][0])}
        elif action == 4:
            row = rng.choice(w.source["top_daily_picks"])
            w.statuses[str(row["event_id"])] = {
                "status": rng.choice(["win", "loss", "void"]), "winner_id": "x", "provider_status": "finished"}
        elif action == 5:
            metric = rng.choice(sorted(ALLOWED_PERIODS))
            w.config["dashboard"]["kpi_cards"][rng.randrange(4)] = {
                "metric": metric, "period": rng.choice(sorted(ALLOWED_PERIODS[metric]))}
        elif action == 6:
            w.outage = {rng.choice(["archive", "statuses", "exclusions"])} if rng.random() < .5 else set()
        elif action == 7:
            w.source["performance_windows"]["30"]["betting"]["overall"]["roi"] = rng.random()
        else:
            w.now += timedelta(minutes=rng.choice([1, 30, 600]))
        filled += sum(value is not None for value in _assert_parity(w, rng.choice(SHARED)))
    assert filled > 600


@pytest.mark.parametrize("metric,period", [(m, p) for m in sorted(ALLOWED_PERIODS) for p in sorted(ALLOWED_PERIODS[m])])
def test_every_metric_and_period_matches_for_tiny_samples(world, metric, period):
    world.config["dashboard"]["kpi_cards"][0] = {"metric": metric, "period": period}
    world.source["results"] = []
    for size in (0, 1, 2):
        world.archive = _results(size, 5, world.now)
        _assert_parity(world)


@pytest.mark.parametrize("days", WINDOW_DAYS)
def test_row_leaves_the_window_without_any_write(world, days):
    world.config["dashboard"]["kpi_cards"][0] = {"metric": "results_success", "period": str(days)}
    world.source["results"] = []
    world.archive = [_row("edge", 0, "top_daily", True)]
    boundary = NOW + timedelta(days=days)
    for offset, expected in ((-1, 1), (0, 1), (1, None)):
        world.now = boundary + timedelta(microseconds=offset)
        assert _assert_parity(world)[0] == expected


def test_reuse_is_real_and_a_rollback_is_current(world, monkeypatch):
    calls = []
    original = shared._calculate
    monkeypatch.setattr(shared, "_calculate", lambda *a: calls.append(1) or original(*a))
    world.source["results"] = []
    world.archive = [_row("one", 1, "top_daily", True)]
    assert [_assert_parity(world, plan)[0] for plan in SHARED] == [1] * 5
    assert len(calls) == 1
    key = result_bet_id(world.archive[0], world.archive[0]["market_publications"][0])
    world.excluded = {key}
    assert _assert_parity(world)[0] is None
    world.excluded = set()
    assert _assert_parity(world)[0] == 1
    assert len(calls) == 2


def test_key_covers_every_field_the_calculation_reads(world):
    seen = set()

    class Recorder(dict):
        def get(self, key, default=None):
            seen.add(key)
            return super().get(key, default)

        def __getitem__(self, key):
            seen.add(key)
            return super().__getitem__(key)

        def __contains__(self, key):
            seen.add(key)
            return super().__contains__(key)

    source = Recorder(world.source, results=_results(6, 3, NOW))
    statuses = {str(r["event_id"]): {"status": "win", "winner_id": "x", "provider_status": "finished"}
                for r in source["top_daily_picks"]}
    seen.clear()
    shared.runtime_settled_results(source, statuses)
    shared.apply_result_exclusions(source, {"a" * 64})
    for metric, periods in ALLOWED_PERIODS.items():
        for period in periods:
            selected_dashboard_cards(source, {"dashboard": {"kpi_cards": [
                {"metric": metric, "period": period}] * 4}}, now=NOW)
    # These are only blanked or dropped in the returned copy, never evaluated.
    assert seen - set(shared.KEY_FIELDS) <= {"performance_window_summary", "performance_subgroups", "betting_performance"}


def test_concurrent_members_calculate_once_and_cannot_alter_the_entry(world, monkeypatch):
    calls = []
    original = shared._calculate
    monkeypatch.setattr(shared, "_calculate", lambda *a: calls.append(1) or original(*a))
    inputs = ({"results": _results(50, 4, NOW)}, {}, set(), True, world.config)
    expected = selected_dashboard_cards(inputs[0], world.config, now=NOW)

    def one(_):
        cards = shared.shared_dashboard_cards(*inputs)
        assert cards == expected
        cards[0]["value"] = "changed by caller"
    with ThreadPoolExecutor(8) as pool:
        list(pool.map(one, range(32)))
    assert len(calls) == 1


def test_unfingerprintable_content_is_calculated_not_guessed(world):
    inputs = ({"results": [], "generated_at": object()}, {}, set(), True, world.config)
    assert len(shared.shared_dashboard_cards(*inputs)) == 4 and not shared._ENTRIES


def test_clock_moving_backwards_recalculates(world):
    world.archive = [_row("one", 3, "top_daily", True)]
    world.now = NOW + timedelta(seconds=1)
    _assert_parity(world)
    world.now = NOW
    _assert_parity(world)


def test_only_kpis_differ_and_no_rows_are_exposed(world):
    world.archive = _results(40, 8, NOW)
    for plan in SHARED:
        world.config["dashboard"]["shared_home_kpis"] = False
        off = world.get(plan)[1]
        world.config["dashboard"]["shared_home_kpis"] = True
        on = world.get(plan)[1]
        assert "dashboard_kpi_shared" not in off and on.pop("dashboard_kpi_shared") is True
        cards = on.pop("dashboard_kpi_cards")
        off.pop("dashboard_kpi_cards")
        assert on == off
        assert all(set(c) <= {"metric", "period", "value", "selected_period", "sample", "selected_source"}
                   and not any(isinstance(v, (dict, list)) for v in c.values()) for c in cards)
    assert all("e8-" not in repr(entry) for entry in shared._ENTRIES.values())


def test_switch_defaults_off_and_is_strict():
    assert not any(shared.enabled(c) for c in (None, {}, {"dashboard": None},
                   {"dashboard": {"shared_home_kpis": "true"}}, {"dashboard": {"shared_home_kpis": 1}}))
    config = json.loads((api.Path(api.__file__).resolve().parents[1] / "web/ui-config.json").read_text())
    assert not shared.enabled(config)
    config["dashboard"]["shared_home_kpis"] = "yes"
    with pytest.raises(ValueError):
        admin_storage.validate_ui_config(config)


def test_anonymous_suspended_and_ineligible_accounts(world, monkeypatch):
    world.archive = _results(5, 2, NOW)
    assert world.get("pro")[0] == 200
    assert world.get("")[0] == 401
    status, body = world.get("expired")
    assert "dashboard_kpi_shared" not in body

    def suspended(*_a):
        raise PermissionError
    monkeypatch.setattr(api, "filter_feed_for_access", suspended)
    assert world.get("pro")[0] == 403


def test_unfinished_shared_calculation_shows_no_member_number(world, monkeypatch):
    def broken(*_a, **_k):
        raise api.AdminStorageUnavailable("overlay")
    monkeypatch.setattr(api, "shared_dashboard_cards", broken)
    body = world.get("pro")[1]
    assert body["dashboard_kpi_cards"] == [] and body["dashboard_kpi_shared"] is True
    assert body["daily_picks"]


def test_new_release_object_and_archive_outage_are_never_confused(world):
    world.source["results"] = [_row("issued", 1, "top_daily", True)]
    world.archive = [_row("stored", 1, "top_daily", False)]
    assert _assert_parity(world)[0] == .5
    world.outage = {"archive"}
    assert _assert_parity(world)[0] == 1
    world.outage = set()
    previous = world.source["results"]
    world.source["results"] = [_row("issued", 1, "top_daily", False)]
    assert _assert_parity(world)[0] == 0
    world.source["results"] = previous  # deploy rollback
    assert _assert_parity(world)[0] == .5


def test_serving_never_mutates_the_issued_rows(world):
    """The cached release is shared by every request and must stay read-only."""
    before = deepcopy(world.source)
    world.archive = deepcopy(world.source["results"])
    for row in world.archive:
        row["market_publications"][0]["result"]["runtime_source"] = "match_status_snapshot"
    for plan in ("admin", *SHARED):
        world.get(plan)
    assert world.source == before


def test_archive_digest_tracks_content_and_shard_boundaries(world):
    load = results_archive.load_settled_results_archive
    world.archive = _results(3, 6, NOW)
    first = load()
    assert first == world.archive and load().content_digest() == first.content_digest()
    world.archive[1]["market_publications"][0]["odds"] = 9.9
    assert load().content_digest() != first.content_digest()


def test_nested_change_in_the_same_issued_list_is_current(world):
    """Regression for the #2432 review: object identity is never trusted."""
    world.archive = []
    issued = world.source["results"] = [_row("issued", 1, "top_daily", True)]
    assert _assert_parity(world)[0] == 1
    issued[0]["market_publications"][0]["result"].update(correct=False, profit_units=-1)
    assert world.source["results"] is issued
    assert _assert_parity(world)[0] == 0


def test_only_scalars_survive_a_request(world):
    import gc
    import weakref

    class Rows(list):
        """A list that supports weak references."""
    rows = Rows([_row("issued", 1, "top_daily", True)])
    world.source["results"] = rows
    gone = weakref.ref(rows)
    world.get("pro")
    world.source["results"] = []
    del rows
    gc.collect()
    assert gone() is None
    for computed_at, until, cards in shared._ENTRIES.values():
        assert isinstance(computed_at, datetime) and (until is None or isinstance(until, datetime))
        assert all(v is None or isinstance(v, (str, int, float)) for c in cards for v in c.values())


def test_switched_off_path_never_digests(world, monkeypatch):
    def forbidden(*_a):
        raise AssertionError("digest computed while the switch is off")
    monkeypatch.setattr(results_archive.SettledArchive, "content_digest", forbidden)
    monkeypatch.setattr(shared, "_digest", forbidden)
    world.config["dashboard"]["shared_home_kpis"] = False
    world.archive = _results(5, 9, NOW)
    assert all(world.get(plan)[0] == 200 for plan in ("admin", *SHARED))


def test_player_data_outside_the_token_is_never_read():
    seen = set()

    class Player(dict):
        def get(self, key, default=None):
            seen.add(key)
            return super().get(key, default)

        def __getitem__(self, key):
            seen.add(key)
            return super().__getitem__(key)

    def rows(prefix, winner_source=None):
        out = []
        for index in range(6):
            row = _row(f"{prefix}{index}", index, "top_daily", True, selection="a")
            row.update(player1=Player(id="a", name="A", rating=1), player2=Player(id="b", name="B", rating=2))
            if winner_source:
                row["market_publications"][0]["result"]["runtime_source"] = winner_source
            out.append(row)
        out[4].pop("event_id")        # identity falls back to player ids
        out[5].pop("event_id")
        out[5]["player1"].pop("id")   # ... and then to names
        return out
    merged = results_archive.merge_settled_results(
        {"results": rows("same")}, rows("same", "match_status_snapshot"), borrow_metadata=True)
    ids = {result_bet_id(row, row["market_publications"][0]) for row in merged["results"][:1]}
    for metric, periods in ALLOWED_PERIODS.items():
        for period in periods:
            shared._calculate(merged, {}, ids, True, {"dashboard": {"kpi_cards": [
                {"metric": metric, "period": period}] * 4}}, NOW)
    assert seen and seen <= {"id", "name"}
    # deepcopy/dict() copy values without choosing a field; only lookups count.


def test_token_follows_identity_fields_but_not_profile_data():
    archive = results_archive.SettledArchive()
    row = _row("one", 1, "top_daily", True)
    row.update(player1={"id": "a", "name": "A", "rating": 1}, player2={"id": "b", "name": "B"})
    token = shared.results_token([row], archive)
    row["player1"]["rating"] = 2
    assert shared.results_token([row], archive) == token
    for field in ("id", "name"):
        changed = deepcopy(row)
        changed["player2"][field] = "changed"
        assert shared.results_token([changed], archive) != token
