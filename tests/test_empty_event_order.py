from dataclasses import replace
from datetime import datetime, timedelta, timezone

from empty_event_order import EMPTY, PROBE, EmptyEventOrder

NOW = datetime(2026, 12, 22, 12, tzinfo=timezone.utc)


def _match(match_factory, name, *, when=NOW - timedelta(days=90), event="7", answer=None):
    marker = {} if answer is None else {"_tbt_statistics": (
        {"status": "available"} if answer else {"status": "unavailable", "reason": EMPTY})}
    return replace(match_factory(name, "1", "2", "1"), scheduled_at=when, tournament="M15 X",
                   tournament_id=event, round_name="Qualification", tournament_level="ITF Men",
                   provider_payload=marker)


def _ask(order, answers):
    asked = []
    for match in order:
        asked.append(match.match_id)
        match.provider_payload = _answered(answers[match.match_id])
    return asked


def _answered(found):
    return {"_tbt_statistics": {"status": "available"} if found else {"status": "unavailable", "reason": EMPTY}}


def test_rest_of_an_empty_day_goes_last_and_nothing_is_dropped(match_factory):
    empty = [_match(match_factory, f"e{n}") for n in range(5)]
    good = [_match(match_factory, f"g{n}", event="8") for n in range(3)]
    order = EmptyEventOrder([*empty, *good], [], NOW)
    asked = _ask(order, {**{m.match_id: False for m in empty}, **{m.match_id: True for m in good}})
    assert asked == ["e0", "e1", "g0", "g1", "g2", "e2", "e3", "e4"]
    assert order.deferred == order.deferred_asked == 3


def test_one_hit_keeps_the_event_and_stored_answers_count(match_factory):
    stored = [_match(match_factory, f"s{n}", answer=False) for n in range(2)]
    fresh = [_match(match_factory, "x"), _match(match_factory, "y", event="8")]
    assert _ask(EmptyEventOrder(fresh, stored, NOW), {"x": False, "y": True}) == ["y", "x"]
    stored.append(_match(match_factory, "hit", answer=True))
    assert _ask(EmptyEventOrder(fresh, stored, NOW), {"x": False, "y": True}) == ["x", "y"]


def test_recent_matches_are_never_deferred(match_factory):
    recent = NOW - timedelta(days=2)
    stored = [_match(match_factory, f"s{n}", when=recent, answer=False) for n in range(50)]
    fresh = [_match(match_factory, "x", when=recent), _match(match_factory, "y", when=recent)]
    order = EmptyEventOrder(fresh, stored, NOW)
    assert _ask(order, {"x": False, "y": False}) == ["x", "y"] and order.deferred == 0


def test_hopeless_rest_is_only_sampled_until_a_sample_has_statistics(match_factory):
    names = [f"e{n}" for n in range(60)]
    stored = [_match(match_factory, f"s{n}", answer=False) for n in range(3)]
    order = EmptyEventOrder([_match(match_factory, name) for name in names], stored, NOW)
    assert _ask(order, dict.fromkeys(names, False)) == names[:PROBE]
    assert (order.deferred, order.deferred_asked, order.not_asked) == (60, PROBE, 60 - PROBE)

    order = EmptyEventOrder([_match(match_factory, name) for name in names], stored, NOW)
    assert _ask(order, {**dict.fromkeys(names, False), "e5": True}) == names
    assert order.not_asked == 0


def test_discovery_spreads_across_days_and_recovers_only_matching_day(match_factory):
    rows = []
    stored = []
    for day in range(25):
        when = NOW - timedelta(days=90 + day)
        stored.extend(_match(match_factory, f"s{day}-{i}", when=when, answer=False) for i in range(2))
        rows.extend(_match(match_factory, f"{day}-{i}", when=when) for i in range(40))
    order = EmptyEventOrder(rows, stored, NOW)
    asked = _ask(order, {m.match_id: m.match_id == "0-0" for m in rows})
    assert asked == [f"{i}-0" for i in range(PROBE)] + [f"0-{i}" for i in range(1, 40)]
    assert order.not_asked == 941
